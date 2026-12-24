import ctypes
import logging
import os
import subprocess
import time
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any, Protocol

from dexter_adapter_windows import WindowsAdapter
from dexter_client import ensure_permissions
from pynput import keyboard
from PySide6.QtCore import SIGNAL, QCoreApplication, QObject, QThread, QTimer, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QWindow
from PySide6.QtQuick import QQuickWindow

from open_skydive.adapters.keys import (
    EscapePair,
    MainThreadCalls,
    PynputKey,
    ShortcutTap,
    parse_shortcut,
)
from open_skydive.adapters.panel_mouse_windows import make_panel_mouse

logger = logging.getLogger(__name__)

FOCUS_WAIT_S = 2.0
FOCUS_POLL_S = 0.02
LISTENER_SETTLE_S = 0.2
ACTIVATION_POLL_MS = 100
WDA_EXCLUDEFROMCAPTURE = 0x00000011
SW_RESTORE = 9
KEYEVENTF_KEYUP = 0x0002
VK_MENU = 0x12
APP_USER_MODEL_ID = "com.steelmanlabs.openskydive"

LISTENER_TEXT = (
    "The keyboard listener did not start, so the shortcut and the double Escape cannot work. "
    "Start OpenSkydive again."
)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def declare(function: Any, restype: Any, *argtypes: Any) -> None:
    function.restype = restype
    function.argtypes = argtypes


declare(user32.GetForegroundWindow, wintypes.HWND)
declare(user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND)
declare(user32.IsWindow, wintypes.BOOL, wintypes.HWND)
declare(user32.IsIconic, wintypes.BOOL, wintypes.HWND)
declare(user32.ShowWindow, wintypes.BOOL, wintypes.HWND, ctypes.c_int)
declare(user32.BringWindowToTop, wintypes.BOOL, wintypes.HWND)
declare(
    user32.GetWindowThreadProcessId, wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
)
declare(user32.AttachThreadInput, wintypes.BOOL, wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
declare(user32.SetWindowDisplayAffinity, wintypes.BOOL, wintypes.HWND, wintypes.DWORD)
declare(user32.keybd_event, None, wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
declare(kernel32.GetCurrentThreadId, wintypes.DWORD)
declare(kernel32.SetConsoleTitleW, wintypes.BOOL, wintypes.LPCWSTR)

ListenerFactory = Callable[..., Any]
PanelMouseFactory = Callable[[QQuickWindow, int], Any]


class FocusError(RuntimeError):
    pass


class InputMonitoringMissing(RuntimeError):
    pass


def name_process(name: str) -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except OSError:
        logger.exception("the app user model id was not set")
    kernel32.SetConsoleTitleW(name)


def open_text_file(path: Path) -> None:
    subprocess.Popen(["notepad.exe", str(path)])


class Workspace(Protocol):
    def frontmost(self) -> int | None: ...

    def process_id(self, window: int) -> int: ...

    def activate(self, window: int) -> bool: ...


class Win32Workspace:
    def frontmost(self) -> int | None:
        return user32.GetForegroundWindow() or None

    def process_id(self, window: int) -> int:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value

    def activate(self, window: int) -> bool:
        if not user32.IsWindow(window):
            return False
        if user32.IsIconic(window):
            user32.ShowWindow(window, SW_RESTORE)
        if user32.SetForegroundWindow(window):
            return True
        foreground = user32.GetForegroundWindow()
        current = kernel32.GetCurrentThreadId()
        threads = {
            user32.GetWindowThreadProcessId(foreground, None) if foreground else 0,
            user32.GetWindowThreadProcessId(window, None),
        } - {0, current}
        attached = [thread for thread in threads if user32.AttachThreadInput(current, thread, True)]
        try:
            user32.BringWindowToTop(window)
            result = bool(user32.SetForegroundWindow(window))
        finally:
            for thread in attached:
                user32.AttachThreadInput(current, thread, False)
        if result:
            return True
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        return bool(user32.SetForegroundWindow(window))


class Windows:
    def __init__(
        self,
        *,
        adapter: WindowsAdapter | None = None,
        listener_factory: ListenerFactory = keyboard.Listener,
        clock: Callable[[], float] = time.monotonic,
        workspace: Workspace | None = None,
        own_pid: int | None = None,
        panel_mouse_factory: PanelMouseFactory = make_panel_mouse,
    ) -> None:
        self.own_pid = os.getpid() if own_pid is None else own_pid
        self.adapter = WindowsAdapter() if adapter is None else adapter
        self.listener_factory = listener_factory
        self.clock = clock
        self.workspace = Win32Workspace() if workspace is None else workspace
        self.panel_mouse_factory = panel_mouse_factory
        self.panel_mouse: Any = None
        self.panel: Any = None
        self.target: int | None = None
        self.listener: Any = None
        self.calls: MainThreadCalls | None = None
        self.poller: QTimer | None = None
        self.waiting_for_front = False
        self.started = False
        self.closed = False

    def start(
        self,
        shortcut: str,
        toggle: Callable[[], None],
        stop: Callable[[], None],
        panel: QQuickWindow,
        panel_mouse_failed: Callable[[str], None],
    ) -> None:
        if self.closed:
            raise RuntimeError("The Windows integration is closed.")
        if self.started:
            raise RuntimeError("The Windows integration already started.")
        shortcut_key = parse_shortcut(shortcut)
        with self.adapter.permissions() as permissions:
            ensure_permissions(permissions)
        self.started = True
        self.remember_target()
        self.start_watching_activation()
        calls = MainThreadCalls()
        self.calls = calls
        tap = ShortcutTap(shortcut_key, lambda: self.post_logged("shortcut tap", calls, toggle))
        escapes = EscapePair(self.clock, lambda: self.post_logged("double escape", calls, stop))
        self.listener = self.listener_factory(
            on_press=lambda key: self.route_press(key, tap, escapes),
            on_release=lambda key: self.route_release(key, tap, escapes),
        )
        self.listener.start()
        self.require_listening()
        self.panel_mouse = self.panel_mouse_factory(panel, self.own_pid)
        self.panel_mouse.failed.connect(panel_mouse_failed)
        self.panel_mouse.start()
        self.panel = panel
        if isinstance(panel, QObject):
            QObject.connect(panel, SIGNAL("typingChanged()"), self.ensure_panel_active)

    @Slot()
    def ensure_panel_active(self) -> None:
        panel = self.panel
        if panel is None or self.closed:
            return
        if panel.property("typing") and not panel.isActive():
            self.workspace.activate(int(panel.winId()))

    def place(self, panel: QWindow, notices: QWindow) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        panel.setPosition(area.x() + (area.width() - panel.width()) // 2, area.y())
        notices.setPosition(area.x() + area.width() - notices.width(), area.y())

    def hide_from_capture(self, window: QWindow) -> None:
        handle = int(window.winId())
        if not user32.SetWindowDisplayAffinity(handle, WDA_EXCLUDEFROMCAPTURE):
            logger.warning("Windows did not hide window %#x from screen capture", handle)

    def restore_focus(self) -> None:
        if not QThread.isMainThread():
            raise RuntimeError("Windows window calls run on the main thread.")
        if self.target is None:
            self.remember_target()
        if self.target is None:
            raise FocusError("No application was in front before the panel was used.")
        if not self.workspace.activate(self.target):
            raise FocusError("The application that was in front did not come forward.")
        self.require_in_front(self.target)
        logger.info("focus restored to window %#x", self.target)

    def require_in_front(self, window: int) -> None:
        deadline = time.monotonic() + FOCUS_WAIT_S
        while True:
            if self.workspace.frontmost() == window:
                return
            if time.monotonic() >= deadline:
                raise FocusError(
                    f"The application with window {window:#x} did not reach the front, "
                    "so typing would go to another application."
                )
            if self.waiting_for_front:
                raise FocusError(
                    f"Focus is already being restored, so the application with window "
                    f"{window:#x} is not in front yet."
                )
            self.waiting_for_front = True
            try:
                QCoreApplication.processEvents()
                time.sleep(FOCUS_POLL_S)
            finally:
                self.waiting_for_front = False

    def cursor(self) -> tuple[float, float]:
        if not QThread.isMainThread():
            raise RuntimeError("Windows window calls run on the main thread.")
        point = QCursor.pos()
        return float(point.x()), float(point.y())

    def request_permissions(self) -> list[str]:
        return []

    def start_watching_activation(self) -> None:
        poller = QTimer()
        poller.setInterval(ACTIVATION_POLL_MS)
        poller.timeout.connect(self.poll_activation)
        poller.start()
        self.poller = poller

    def other_front_window(self) -> int | None:
        front = self.workspace.frontmost()
        if front is None:
            return None
        pid = self.workspace.process_id(front)
        if pid in (0, self.own_pid):
            return None
        return front

    def poll_activation(self) -> None:
        front = self.other_front_window()
        if front is not None:
            self.note_activation(front)

    def note_activation(self, window: int) -> None:
        if window != self.target:
            self.target = window
            logger.info("target is now window %#x", window)

    def close(self) -> None:
        self.closed = True
        if self.calls is not None:
            self.calls.closed = True
        if self.poller is not None:
            self.poller.stop()
            self.poller = None
        if self.listener is not None:
            self.listener.stop()
            self.listener = None
        if self.panel_mouse is not None:
            self.panel_mouse.close()
            self.panel_mouse = None
        self.panel = None

    def require_listening(self) -> None:
        self.listener.wait()
        self.listener.join(LISTENER_SETTLE_S)
        if not self.listener.is_alive():
            self.close()
            raise InputMonitoringMissing(LISTENER_TEXT)

    def route_press(self, key: PynputKey, tap: ShortcutTap, escapes: EscapePair) -> None:
        tap.press(key)
        escapes.press(key)

    def route_release(self, key: PynputKey, tap: ShortcutTap, escapes: EscapePair) -> None:
        tap.release(key)
        escapes.release(key)

    def post_logged(self, name: str, calls: MainThreadCalls, callback: Callable[[], None]) -> None:
        logger.info("%s received", name)
        self.post(calls, callback)

    def post(self, calls: MainThreadCalls, callback: Callable[[], None]) -> None:
        def run() -> None:
            self.remember_target()
            callback()

        calls.post(run)

    def remember_target(self) -> None:
        front = self.other_front_window()
        if front is not None:
            self.note_activation(front)

import ctypes
import logging
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QScreen
from PySide6.QtQuick import QQuickWindow

from open_skydive.adapters.panel_mouse import (
    HIDDEN_PANEL,
    TAP_START_S,
    TAP_STOP_S,
    ClickRouter,
    MouseButton,
    MouseInput,
    MouseKind,
    PanelMouse,
    PanelShape,
    Route,
    ShapeBoard,
    read_panel_shape,
)

logger = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_MOUSE_LL = 14
HC_ACTION = 0
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000
PM_REMOVE = 0x0001
QS_ALLINPUT = 0x04FF
WAIT_TIMEOUT = 0x0102
WAIT_FAILED = 0xFFFFFFFF
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
LLMHF_INJECTED = 0x00000001
LLMHF_LOWER_IL_INJECTED = 0x00000002
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
SM_CXDOUBLECLK = 36
SM_CYDOUBLECLK = 37
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
MONITOR_DEFAULTTONEAREST = 2
INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MAX_COORDINATE = 65535
PROBE_EVERY_S = 2.0
PROBE_WAIT_S = 0.25

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = (
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class INPUT(ctypes.Structure):
    class _Input(ctypes.Union):
        _fields_ = (("mi", MOUSEINPUT),)

    _fields_ = (("type", wintypes.DWORD), ("input", _Input))


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    )


def declare(function: Any, restype: Any, *argtypes: Any) -> None:
    function.restype = restype
    function.argtypes = argtypes


declare(
    user32.SetWindowsHookExW,
    wintypes.HHOOK,
    ctypes.c_int,
    HOOKPROC,
    wintypes.HINSTANCE,
    wintypes.DWORD,
)
declare(
    user32.CallNextHookEx, LRESULT, wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)
declare(user32.UnhookWindowsHookEx, wintypes.BOOL, wintypes.HHOOK)
declare(
    user32.PeekMessageW,
    wintypes.BOOL,
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
)
declare(
    user32.MsgWaitForMultipleObjects,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.BOOL,
    wintypes.DWORD,
    wintypes.DWORD,
)
declare(
    user32.PostThreadMessageW,
    wintypes.BOOL,
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)
declare(user32.GetKeyState, ctypes.c_short, ctypes.c_int)
declare(user32.GetCursorPos, wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
declare(user32.SetCursorPos, wintypes.BOOL, ctypes.c_int, ctypes.c_int)
declare(user32.SendInput, wintypes.UINT, wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
declare(user32.GetDoubleClickTime, wintypes.UINT)
declare(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
declare(user32.MonitorFromWindow, wintypes.HMONITOR, wintypes.HWND, wintypes.DWORD)
declare(user32.GetMonitorInfoW, wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
declare(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
declare(kernel32.GetCurrentThreadId, wintypes.DWORD)

BUTTON_EVENTS = {
    WM_LBUTTONDOWN: (MouseKind.PRESS, MouseButton.LEFT),
    WM_LBUTTONUP: (MouseKind.RELEASE, MouseButton.LEFT),
    WM_RBUTTONDOWN: (MouseKind.PRESS, MouseButton.RIGHT),
    WM_RBUTTONUP: (MouseKind.RELEASE, MouseButton.RIGHT),
    WM_MBUTTONDOWN: (MouseKind.PRESS, MouseButton.OTHER),
    WM_MBUTTONUP: (MouseKind.RELEASE, MouseButton.OTHER),
}


def monitor_rect(window: QQuickWindow) -> tuple[int, int, int, int] | None:
    handle = user32.MonitorFromWindow(int(window.winId()), MONITOR_DEFAULTTONEAREST)
    if not handle:
        return None
    info = MONITORINFOEXW()
    info.cbSize = ctypes.sizeof(MONITORINFOEXW)
    if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
        return None
    bounds = info.rcMonitor
    return bounds.left, bounds.top, bounds.right - bounds.left, bounds.bottom - bounds.top


class ScreenMapping:
    def __init__(self, screen: QScreen, native: tuple[int, int, int, int] | None = None) -> None:
        self.logical = screen.geometry().topLeft()
        self.scale = screen.devicePixelRatio()
        if native is None:
            self.origin = QPointF(self.logical)
            self.scale = 1.0
        else:
            self.origin = QPointF(native[0], native[1])

    def to_physical(self, point: QPointF) -> QPointF:
        return QPointF(
            self.origin.x() + (point.x() - self.logical.x()) * self.scale,
            self.origin.y() + (point.y() - self.logical.y()) * self.scale,
        )

    def to_physical_rect(self, rect: QRectF) -> QRectF:
        return QRectF(self.to_physical(rect.topLeft()), self.to_physical(rect.bottomRight()))

    def to_logical(self, x: float, y: float) -> QPointF:
        return QPointF(
            self.logical.x() + (x - self.origin.x()) / self.scale,
            self.logical.y() + (y - self.origin.y()) / self.scale,
        )


def screen_mapping(window: QQuickWindow) -> ScreenMapping:
    return ScreenMapping(window.screen(), monitor_rect(window))


def physical_shape(shape: PanelShape, window: QQuickWindow) -> PanelShape:
    if shape.window is None:
        return HIDDEN_PANEL
    mapping = screen_mapping(window)
    return PanelShape(
        mapping.to_physical_rect(shape.window),
        tuple(mapping.to_physical_rect(area) for area in shape.clickable),
    )


def probe_axis(value: int, origin_index: int, span_index: int) -> int:
    origin = user32.GetSystemMetrics(origin_index)
    span = max(user32.GetSystemMetrics(span_index) - 1, 1)
    return round((value - origin) * MAX_COORDINATE / span)


def probe_input() -> bool:
    position = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(position)):
        return False
    event = INPUT()
    event.type = INPUT_MOUSE
    event.input.mi = MOUSEINPUT(
        probe_axis(position.x, SM_XVIRTUALSCREEN, SM_CXVIRTUALSCREEN),
        probe_axis(position.y, SM_YVIRTUALSCREEN, SM_CYVIRTUALSCREEN),
        0,
        MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
        0,
        0,
    )
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) != 1:
        return False
    moved = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(moved)) and (moved.x, moved.y) != (position.x, position.y):
        user32.SetCursorPos(position.x, position.y)
    return True


class WindowsPanelMouse(PanelMouse):
    def publish_shape(self) -> None:
        self.board.publish(physical_shape(read_panel_shape(self.window), self.window))

    def hand_over(self, mouse: MouseInput, route: Route) -> None:
        mapping = screen_mapping(self.window)
        point = mapping.to_logical(mouse.x, mouse.y)
        super().hand_over(replace(mouse, x=point.x(), y=point.y()), route)


class MouseTap:
    def __init__(
        self,
        own_pid: int,
        board: ShapeBoard,
        deliver: Callable[[MouseInput, Route], None],
        on_failure: Callable[[Exception], None],
    ) -> None:
        self.own_pid = own_pid
        self.board = board
        self.deliver = deliver
        self.on_failure = on_failure
        self.router = ClickRouter()
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.hook: Any = None
        self.thread_id: int | None = None
        self.stopped = False
        self.failed = False
        self.held: set[MouseButton] = set()
        self.last_down: tuple[MouseButton, float, int, int] | None = None
        self.seen_count = 0
        self.callback = HOOKPROC(self.seen)
        self.thread = threading.Thread(target=self.run, name="panel-mouse", daemon=True)

    def start(self) -> None:
        self.thread.start()
        if not self.ready.wait(TAP_START_S):
            raise RuntimeError(f"the panel mouse hook did not start within {TAP_START_S:g} s")
        if self.hook is None:
            raise RuntimeError("Windows refused the mouse hook that gives the panel your clicks.")

    def run(self) -> None:
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_NOREMOVE)
        with self.lock:
            self.thread_id = kernel32.GetCurrentThreadId()
        armed = self.arm()
        self.ready.set()
        if not armed:
            return
        try:
            self.pump(message)
        except Exception as error:  # noqa: BLE001
            self.fail(error)
        finally:
            with self.lock:
                hook, self.hook = self.hook, None
            if hook:
                user32.UnhookWindowsHookEx(hook)

    def arm(self) -> bool:
        hook = user32.SetWindowsHookExW(
            WH_MOUSE_LL, self.callback, kernel32.GetModuleHandleW(None), 0
        )
        with self.lock:
            self.hook = hook or None
        return bool(hook)

    def pump(self, message: wintypes.MSG) -> None:
        while True:
            with self.lock:
                if self.stopped:
                    return
            due = time.monotonic() + PROBE_EVERY_S
            while True:
                timeout_ms = max(0, round((due - time.monotonic()) * 1000))
                result = user32.MsgWaitForMultipleObjects(0, None, False, timeout_ms, QS_ALLINPUT)
                if result == WAIT_FAILED:
                    raise ctypes.WinError(ctypes.get_last_error())
                if not self.drain(message):
                    return
                if time.monotonic() >= due:
                    break
            self.check_alive(message)

    def drain(self, message: wintypes.MSG) -> bool:
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_REMOVE):
            if message.message == WM_QUIT:
                return False
        return True

    def check_alive(self, message: wintypes.MSG) -> None:
        with self.lock:
            if self.stopped or self.hook is None:
                return
            before = self.seen_count
        if not probe_input():
            return
        deadline = time.monotonic() + PROBE_WAIT_S
        while time.monotonic() < deadline:
            wait_ms = max(1, round((deadline - time.monotonic()) * 1000))
            result = user32.MsgWaitForMultipleObjects(0, None, False, wait_ms, QS_ALLINPUT)
            if result == WAIT_FAILED:
                raise ctypes.WinError(ctypes.get_last_error())
            if not self.drain(message):
                return
            if self.seen_count != before:
                return
        self.rearm()

    def rearm(self) -> None:
        with self.lock:
            old, self.hook = self.hook, None
            stopped = self.stopped
        if old:
            user32.UnhookWindowsHookEx(old)
        if stopped:
            return
        logger.warning("Windows stopped calling the panel mouse hook, so it is armed again")
        if not self.arm():
            self.fail(
                RuntimeError("Windows refused the mouse hook that gives the panel your clicks.")
            )

    def seen(self, code: int, kind: int, data: int) -> int:
        self.seen_count += 1
        if code == HC_ACTION:
            try:
                mouse = self.read(kind, data)
                if mouse is not None:
                    route = self.router.route(mouse, self.board.current())
                    if route is not Route.PASS:
                        self.deliver(mouse, route)
                    if route is Route.TAKE:
                        return 1
            except Exception as error:  # noqa: BLE001
                self.fail(error)
        return user32.CallNextHookEx(None, code, kind, data)

    def read(self, kind: int, data: int) -> MouseInput | None:
        event = ctypes.cast(data, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
        injected = bool(event.flags & (LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED))
        if kind == WM_MOUSEMOVE:
            mouse_kind = MouseKind.DRAG if self.held else MouseKind.MOVE
            return MouseInput(
                mouse_kind, event.pt.x, event.pt.y, injected, None, 1, self.modifiers()
            )
        mapped = BUTTON_EVENTS.get(kind)
        if mapped is None:
            return None
        mouse_kind, button = mapped
        if mouse_kind is MouseKind.PRESS:
            self.held.add(button)
            clicks = self.clicks(button, event.pt, injected=injected)
        else:
            self.held.discard(button)
            clicks = 1
        return MouseInput(
            mouse_kind, event.pt.x, event.pt.y, injected, button, clicks, self.modifiers()
        )

    def clicks(self, button: MouseButton, point: wintypes.POINT, *, injected: bool) -> int:
        if injected:
            return 1
        now = time.monotonic()
        previous, self.last_down = self.last_down, (button, now, point.x, point.y)
        if previous is None:
            return 1
        last_button, last_at, last_x, last_y = previous
        within_time = now - last_at <= user32.GetDoubleClickTime() / 1000
        within_rect = abs(point.x - last_x) <= user32.GetSystemMetrics(SM_CXDOUBLECLK) and abs(
            point.y - last_y
        ) <= user32.GetSystemMetrics(SM_CYDOUBLECLK)
        if last_button is button and within_time and within_rect:
            self.last_down = None
            return 2
        return 1

    def modifiers(self) -> Qt.KeyboardModifier:
        modifiers = Qt.KeyboardModifier.NoModifier
        if user32.GetKeyState(VK_SHIFT) & 0x8000:
            modifiers |= Qt.KeyboardModifier.ShiftModifier
        if user32.GetKeyState(VK_CONTROL) & 0x8000:
            modifiers |= Qt.KeyboardModifier.ControlModifier
        if user32.GetKeyState(VK_MENU) & 0x8000:
            modifiers |= Qt.KeyboardModifier.AltModifier
        if (user32.GetKeyState(VK_LWIN) | user32.GetKeyState(VK_RWIN)) & 0x8000:
            modifiers |= Qt.KeyboardModifier.MetaModifier
        return modifiers

    def fail(self, error: Exception) -> None:
        with self.lock:
            if self.stopped or self.failed:
                return
            self.failed = True
        self.on_failure(error)

    def stop(self) -> None:
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            thread_id = self.thread_id
        if thread_id is not None:
            user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
        if self.thread.is_alive():
            self.thread.join(TAP_STOP_S)
            if self.thread.is_alive():
                raise RuntimeError(f"the panel mouse hook did not stop within {TAP_STOP_S:g} s")


def make_panel_mouse(window: QQuickWindow, own_pid: int) -> WindowsPanelMouse:
    return WindowsPanelMouse(window, own_pid, MouseTap)

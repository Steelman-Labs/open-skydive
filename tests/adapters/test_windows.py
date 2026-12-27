import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest
from dexter_adapter_windows import WindowsAdapter
from pynput.keyboard import Key, KeyCode
from PySide6.QtGui import QGuiApplication, QWindow

import open_skydive.adapters.windows as windows_module
from open_skydive.adapters.windows import FocusError, InputMonitoringMissing, Windows

OWN_PID = 1
TARGET_PID = 500
TARGET_WINDOW = 0x500
OTHER_WINDOW = 0x507
OWN_WINDOW = 0x501


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeListener:
    def __init__(self, on_press, on_release):
        self.on_press = on_press
        self.on_release = on_release
        self.started = False
        self.stopped = False
        self.alive = True
        self.waited = False
        self.joined = None

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def wait(self):
        self.waited = True

    def join(self, timeout):
        self.joined = timeout

    def is_alive(self):
        return self.alive

    def press(self, key):
        self.on_press(key)

    def release(self, key):
        self.on_release(key)

    def tap(self, key):
        self.press(key)
        self.release(key)


@dataclass
class FakeWorkspace:
    front: int | None = TARGET_WINDOW
    pids: dict[int, int] = field(
        default_factory=lambda: {TARGET_WINDOW: TARGET_PID, OTHER_WINDOW: TARGET_PID + 7}
    )
    activated: list[int] = field(default_factory=list)
    refuses: bool = False

    def frontmost(self):
        return self.front

    def process_id(self, window):
        if window == OWN_WINDOW:
            return OWN_PID
        return self.pids.get(window, 0)

    def activate(self, window):
        if self.refuses:
            return False
        self.activated.append(window)
        self.front = window
        return True

    def switch_to(self, window):
        self.front = window


class FakePermissions:
    def missing(self):
        return []

    def request(self, permission):
        raise AssertionError("Windows has no permissions to request")


class FakeAdapter:
    @contextmanager
    def permissions(self):
        yield FakePermissions()


class FakeFailedSignal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)


class FakePanelMouse:
    def __init__(self, window, own_pid):
        self.window = window
        self.own_pid = own_pid
        self.failed = FakeFailedSignal()
        self.started = False
        self.closed = 0

    def start(self):
        self.started = True

    def close(self):
        self.closed += 1


class Rig:
    def __init__(self, listener_alive=True):
        self.panel_mice = []
        self.panel_window = object()
        self.mouse_failures = []
        self.listener_alive = listener_alive
        self.clock = FakeClock()
        self.workspace = FakeWorkspace()
        self.listeners = []
        self.calls = []
        self.windows = Windows(
            adapter=FakeAdapter(),
            listener_factory=self.make_listener,
            clock=self.clock,
            workspace=self.workspace,
            own_pid=OWN_PID,
            panel_mouse_factory=self.make_panel_mouse,
        )

    def make_panel_mouse(self, window, own_pid):
        made = FakePanelMouse(window, own_pid)
        self.panel_mice.append(made)
        return made

    def make_listener(self, on_press, on_release):
        listener = FakeListener(on_press, on_release)
        listener.alive = self.listener_alive
        self.listeners.append(listener)
        return listener

    def start(self, shortcut="alt_r"):
        self.windows.start(
            shortcut,
            lambda: self.calls.append("toggle"),
            lambda: self.calls.append("stop"),
            self.panel_window,
            self.mouse_failures.append,
        )
        return self.listeners[-1]


@pytest.fixture
def rig(qapp):
    made = Rig()
    yield made
    made.windows.close()


def test_the_production_windows_exposes_a_dexter_windows_adapter(qapp):
    assert isinstance(Windows().adapter, WindowsAdapter)


def test_start_routes_the_user_mouse_to_the_panel_and_close_stops_it(rig):
    rig.start()

    (panel_mouse,) = rig.panel_mice
    assert (panel_mouse.window, panel_mouse.own_pid) == (rig.panel_window, OWN_PID)
    assert panel_mouse.started
    assert panel_mouse.failed.slots == [rig.mouse_failures.append]
    rig.windows.close()
    rig.windows.close()
    assert panel_mouse.closed == 1


def test_start_starts_the_listener(rig):
    listener = rig.start()

    assert listener.started


def test_start_twice_raises(rig):
    rig.start()

    with pytest.raises(RuntimeError, match="already started"):
        rig.start()


def test_an_unknown_shortcut_raises(rig):
    with pytest.raises(ValueError, match="not_a_key"):
        rig.start("not_a_key")

    assert rig.listeners == []


def test_a_shortcut_of_one_character_raises(rig):
    with pytest.raises(ValueError, match="shortcut"):
        rig.start("a")


def test_a_shortcut_in_angle_brackets_is_accepted(rig):
    listener = rig.start("<alt_r>")

    listener.tap(Key.alt_r)

    assert rig.calls == ["toggle"]


def test_a_tap_of_the_shortcut_toggles(rig):
    listener = rig.start()

    listener.tap(Key.alt_r)

    assert rig.calls == ["toggle"]


def test_the_right_alt_key_the_listener_reports_as_alt_gr_toggles(rig):
    listener = rig.start("alt_r")

    listener.tap(Key.alt_gr)

    assert rig.calls == ["toggle"]


def test_a_keycode_carrying_the_shortcut_virtual_key_toggles(rig):
    listener = rig.start("alt_r")

    listener.tap(KeyCode.from_vk(165))

    assert rig.calls == ["toggle"]


def test_the_shortcut_tap_and_the_double_escape_are_logged(rig, caplog):
    listener = rig.start()

    with caplog.at_level("INFO"):
        listener.tap(Key.alt_r)
        listener.tap(Key.esc)
        rig.clock.advance(0.5)
        listener.tap(Key.esc)

    assert "shortcut tap received" in caplog.text
    assert "double escape received" in caplog.text


def test_a_stale_press_of_another_key_does_not_block_a_clean_tap(rig):
    listener = rig.start()
    listener.press(KeyCode.from_char("a"))

    listener.tap(Key.alt_r)

    assert rig.calls == ["toggle"]


def test_another_key_pressed_between_the_shortcut_press_and_release_does_not_fire(rig):
    listener = rig.start()

    listener.press(Key.alt_r)
    listener.press(KeyCode.from_char("a"))
    listener.release(Key.alt_r)

    assert rig.calls == []


def test_another_key_released_between_the_shortcut_press_and_release_still_fires(rig):
    listener = rig.start()

    listener.press(Key.alt_r)
    listener.release(KeyCode.from_char("a"))
    listener.release(Key.alt_r)

    assert rig.calls == ["toggle"]


def test_two_taps_toggle_twice(rig):
    listener = rig.start()

    listener.tap(Key.alt_r)
    listener.tap(Key.alt_r)

    assert rig.calls == ["toggle", "toggle"]


def test_escape_twice_within_the_window_stops_the_task(rig):
    listener = rig.start()

    listener.tap(Key.esc)
    rig.clock.advance(0.5)
    listener.tap(Key.esc)

    assert rig.calls == ["stop"]


def test_escape_twice_after_the_window_does_not_stop(rig):
    listener = rig.start()

    listener.tap(Key.esc)
    rig.clock.advance(1.5)
    listener.tap(Key.esc)

    assert rig.calls == []


def test_escape_held_down_does_not_count_twice(rig):
    listener = rig.start()

    listener.press(Key.esc)
    rig.clock.advance(0.2)
    listener.press(Key.esc)

    assert rig.calls == []


def test_a_listener_that_dies_after_start_raises_and_is_cleaned_up(qapp):
    rig = Rig(listener_alive=False)

    with pytest.raises(InputMonitoringMissing, match="keyboard listener"):
        rig.start()

    assert rig.listeners[0].waited
    assert rig.listeners[0].stopped
    assert rig.panel_mice == []
    assert rig.windows.poller is None


def test_a_live_listener_is_waited_for_before_start_returns(rig):
    listener = rig.start()

    assert listener.waited


def test_close_stops_the_activation_poller(rig):
    rig.start()

    rig.windows.close()

    assert rig.windows.poller is None


class FakePanelWindow:
    def __init__(self, typing=True, active=False, handle=0x777):
        self.typing = typing
        self.active = active
        self.handle = handle

    def property(self, name):
        return self.typing

    def isActive(self):
        return self.active

    def winId(self):
        return self.handle


def test_typing_in_the_panel_brings_the_panel_to_the_front(rig):
    rig.start()
    rig.windows.panel = FakePanelWindow(typing=True, active=False)

    rig.windows.ensure_panel_active()

    assert rig.workspace.activated == [0x777]


def test_an_already_active_panel_is_not_activated_again(rig):
    rig.start()
    rig.windows.panel = FakePanelWindow(typing=True, active=True)

    rig.windows.ensure_panel_active()

    assert rig.workspace.activated == []


def test_ending_typing_does_not_activate_the_panel(rig):
    rig.start()
    rig.windows.panel = FakePanelWindow(typing=False, active=False)

    rig.windows.ensure_panel_active()

    assert rig.workspace.activated == []


def test_poll_activation_remembers_the_window_of_another_app(rig):
    rig.start()
    rig.workspace.switch_to(OTHER_WINDOW)

    rig.windows.poll_activation()
    rig.windows.restore_focus()

    assert rig.workspace.activated == [OTHER_WINDOW]


def test_poll_activation_ignores_this_apps_own_window(rig):
    rig.start()
    rig.workspace.switch_to(OWN_WINDOW)

    rig.windows.poll_activation()

    assert rig.windows.target == TARGET_WINDOW


def test_poll_activation_ignores_a_window_that_names_no_process(rig):
    rig.start()
    rig.workspace.switch_to(0xDEAD)

    rig.windows.poll_activation()

    assert rig.windows.target == TARGET_WINDOW


def test_restore_focus_raises_when_no_other_app_was_in_front(qapp):
    workspace = FakeWorkspace(front=OWN_WINDOW)
    windows = Windows(
        adapter=FakeAdapter(), workspace=workspace, own_pid=OWN_PID, panel_mouse_factory=None
    )

    with pytest.raises(FocusError, match="No application was in front"):
        windows.restore_focus()


def test_restore_focus_raises_when_the_application_does_not_come_forward(rig):
    rig.start()
    rig.workspace.refuses = True

    with pytest.raises(FocusError, match="did not come forward"):
        rig.windows.restore_focus()


def test_restore_focus_raises_when_the_application_never_reaches_the_front(rig, monkeypatch):
    rig.start()
    rig.workspace.switch_to(OTHER_WINDOW)
    monkeypatch.setattr(rig.workspace, "activate", lambda window: True)
    monkeypatch.setattr(windows_module, "FOCUS_WAIT_S", 0.05)
    monkeypatch.setattr(windows_module, "FOCUS_POLL_S", 0.001)

    with pytest.raises(FocusError, match="did not reach the front"):
        rig.windows.restore_focus()


def test_a_restore_that_reenters_while_waiting_raises_instead_of_pumping_again(rig, monkeypatch):
    rig.start()
    rig.workspace.switch_to(OTHER_WINDOW)
    monkeypatch.setattr(rig.workspace, "activate", lambda window: True)
    monkeypatch.setattr(windows_module, "FOCUS_WAIT_S", 0.05)
    monkeypatch.setattr(windows_module, "FOCUS_POLL_S", 0.001)
    reentered = []

    def process_events():
        try:
            rig.windows.restore_focus()
        except FocusError as error:
            reentered.append(error)

    monkeypatch.setattr(
        windows_module, "QCoreApplication", SimpleNamespace(processEvents=process_events)
    )

    with pytest.raises(FocusError, match="did not reach the front"):
        rig.windows.restore_focus()

    assert reentered
    assert all("already being restored" in str(error) for error in reentered)


def test_restore_focus_from_another_thread_raises(rig):
    rig.start()
    errors = []

    def run():
        try:
            rig.windows.restore_focus()
        except RuntimeError as error:
            errors.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()

    assert len(errors) == 1


def test_cursor_from_another_thread_raises(rig):
    errors = []

    def run():
        try:
            rig.windows.cursor()
        except RuntimeError as error:
            errors.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()

    assert len(errors) == 1


def test_cursor_returns_the_pointer_position(rig):
    x, y = rig.windows.cursor()

    assert isinstance(x, float)
    assert isinstance(y, float)


def test_request_permissions_asks_for_nothing_on_windows(rig):
    assert rig.windows.request_permissions() == []


def test_place_puts_the_panel_at_the_top_center_and_the_notices_at_the_top_right(rig):
    panel = QWindow()
    panel.resize(400, 80)
    notices = QWindow()
    notices.resize(300, 500)
    area = QGuiApplication.primaryScreen().availableGeometry()

    rig.windows.place(panel, notices)

    assert (panel.x(), panel.y()) == (area.x() + (area.width() - 400) // 2, area.y())
    assert (notices.x(), notices.y()) == (area.x() + area.width() - 300, area.y())


class FakeUser32:
    def __init__(self):
        self.hidden = []

    def SetWindowDisplayAffinity(self, handle, affinity):
        self.hidden.append((handle, affinity))
        return True


class FakeWindow:
    def __init__(self, handle):
        self.handle = handle

    def winId(self):
        return self.handle


def test_hide_from_capture_excludes_the_window_from_screen_capture(rig, monkeypatch):
    fake = FakeUser32()
    monkeypatch.setattr(windows_module, "user32", fake)

    rig.windows.hide_from_capture(FakeWindow(0x1234))

    assert fake.hidden == [(0x1234, windows_module.WDA_EXCLUDEFROMCAPTURE)]


def test_open_text_file_opens_notepad(monkeypatch):
    calls = []
    monkeypatch.setattr(windows_module.subprocess, "Popen", lambda command: calls.append(command))

    windows_module.open_text_file(Path("x.env"))

    assert calls == [["notepad.exe", "x.env"]]


def test_name_process_sets_the_console_title(monkeypatch):
    titles = []
    monkeypatch.setattr(windows_module, "kernel32", SimpleNamespace(SetConsoleTitleW=titles.append))

    windows_module.name_process("NamedForTest")

    assert titles == ["NamedForTest"]

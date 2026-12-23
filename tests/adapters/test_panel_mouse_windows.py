import ctypes
import os
from ctypes import wintypes

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt
from PySide6.QtQuick import QQuickWindow

import open_skydive.adapters.panel_mouse_windows as panel_mouse_windows
from open_skydive.adapters.panel_mouse import (
    HIDDEN_PANEL,
    MouseButton,
    MouseInput,
    MouseKind,
    PanelShape,
    Route,
    ShapeBoard,
    read_panel_shape,
)
from open_skydive.adapters.panel_mouse_windows import (
    LLMHF_INJECTED,
    MONITOR_DEFAULTTONEAREST,
    MSLLHOOKSTRUCT,
    WAIT_TIMEOUT,
    WM_LBUTTONDOWN,
    WM_LBUTTONUP,
    WM_MOUSEMOVE,
    WM_RBUTTONDOWN,
    MouseTap,
    ScreenMapping,
    WindowsPanelMouse,
    monitor_rect,
    physical_shape,
)
from open_skydive.panel.panel import Panel

OWN_PID = 4242
PANEL = PanelShape(QRectF(100, 0, 600, 120), (QRectF(380, 16, 40, 40),))
BUTTON = (400.0, 36.0)
EMPTY_PANEL_SPACE = (150.0, 100.0)
OUTSIDE = (900.0, 500.0)


def hook_event(x, y, flags=0):
    struct = MSLLHOOKSTRUCT()
    struct.pt = wintypes.POINT(round(x), round(y))
    struct.flags = flags
    return struct


def make_tap(board=None, delivered=None, failures=None):
    return MouseTap(
        OWN_PID,
        ShapeBoard() if board is None else board,
        (lambda *pair: None) if delivered is None else (lambda *pair: delivered.append(pair)),
        (lambda error: None) if failures is None else failures.append,
    )


def press(tap, at, kind=WM_LBUTTONDOWN, flags=0):
    struct = hook_event(*at, flags=flags)
    return tap.read(kind, ctypes.addressof(struct))


def test_a_left_press_is_read_as_a_press_of_the_left_button():
    mouse = press(make_tap(), BUTTON)

    assert mouse.kind is MouseKind.PRESS
    assert mouse.button is MouseButton.LEFT
    assert (mouse.x, mouse.y) == BUTTON
    assert mouse.from_this_app is False
    assert mouse.clicks == 1


def test_a_right_press_is_read_as_a_press_of_the_right_button():
    mouse = press(make_tap(), BUTTON, kind=WM_RBUTTONDOWN)

    assert mouse.kind is MouseKind.PRESS
    assert mouse.button is MouseButton.RIGHT


def test_an_injected_press_comes_from_this_app():
    mouse = press(make_tap(), BUTTON, flags=LLMHF_INJECTED)

    assert mouse.from_this_app is True


def test_a_move_with_no_button_down_is_a_move_and_a_move_while_held_is_a_drag():
    tap = make_tap()

    assert press(tap, OUTSIDE, kind=WM_MOUSEMOVE).kind is MouseKind.MOVE
    press(tap, BUTTON)
    assert press(tap, OUTSIDE, kind=WM_MOUSEMOVE).kind is MouseKind.DRAG
    assert press(tap, BUTTON, kind=WM_LBUTTONUP).kind is MouseKind.RELEASE
    assert press(tap, OUTSIDE, kind=WM_MOUSEMOVE).kind is MouseKind.MOVE


def test_a_quick_second_press_on_the_same_spot_counts_as_a_double_click():
    tap = make_tap()

    first = press(tap, BUTTON)
    press(tap, BUTTON, kind=WM_LBUTTONUP)
    second = press(tap, BUTTON)

    assert (first.clicks, second.clicks) == (1, 2)


def test_a_press_of_another_button_is_not_a_double_click():
    tap = make_tap()

    press(tap, BUTTON)
    other = press(tap, BUTTON, kind=WM_RBUTTONDOWN)

    assert other.clicks == 1


def test_a_press_far_from_the_first_is_not_a_double_click():
    tap = make_tap()

    press(tap, BUTTON)
    far = press(tap, OUTSIDE)

    assert far.clicks == 1


def test_the_tap_swallows_a_user_press_on_a_panel_button_and_hands_it_to_the_panel():
    board = ShapeBoard()
    board.publish(PANEL)
    delivered = []
    tap = make_tap(board=board, delivered=delivered)
    struct = hook_event(*BUTTON)

    result = tap.seen(0, WM_LBUTTONDOWN, ctypes.addressof(struct))

    assert result == 1
    [(mouse, route)] = delivered
    assert route is Route.TAKE
    assert (mouse.kind, mouse.button, mouse.x, mouse.y, mouse.from_this_app) == (
        MouseKind.PRESS,
        MouseButton.LEFT,
        BUTTON[0],
        BUTTON[1],
        False,
    )


def test_a_user_press_outside_the_panel_passes_through():
    board = ShapeBoard()
    board.publish(PANEL)
    delivered = []
    tap = make_tap(board=board, delivered=delivered)
    struct = hook_event(*OUTSIDE)

    result = tap.seen(0, WM_LBUTTONDOWN, ctypes.addressof(struct))

    assert result == 0
    assert delivered == []


def test_an_injected_press_on_a_panel_button_passes_through():
    board = ShapeBoard()
    board.publish(PANEL)
    delivered = []
    tap = make_tap(board=board, delivered=delivered)
    struct = hook_event(*BUTTON, flags=LLMHF_INJECTED)

    result = tap.seen(0, WM_LBUTTONDOWN, ctypes.addressof(struct))

    assert result == 0
    assert delivered == []


def test_a_user_press_on_empty_panel_space_passes_through():
    board = ShapeBoard()
    board.publish(PANEL)
    delivered = []
    tap = make_tap(board=board, delivered=delivered)
    struct = hook_event(*EMPTY_PANEL_SPACE)

    result = tap.seen(0, WM_LBUTTONDOWN, ctypes.addressof(struct))

    assert result == 0
    assert delivered == []


def test_a_user_move_over_the_panel_is_shown_and_leaving_is_told_once():
    board = ShapeBoard()
    board.publish(PANEL)
    delivered = []
    tap = make_tap(board=board, delivered=delivered)

    for at in (OUTSIDE, BUTTON, OUTSIDE, OUTSIDE):
        struct = hook_event(*at)
        assert tap.seen(0, WM_MOUSEMOVE, ctypes.addressof(struct)) == 0

    assert [route for _, route in delivered] == [Route.SHOW, Route.LEAVE]


def test_a_tap_that_breaks_on_an_event_passes_it_and_reports_once():
    failures = []
    tap = make_tap(failures=failures)
    tap.board = None
    struct = hook_event(*BUTTON)

    assert tap.seen(0, WM_LBUTTONDOWN, ctypes.addressof(struct)) == 0
    assert tap.seen(0, WM_LBUTTONDOWN, ctypes.addressof(struct)) == 0
    assert len(failures) == 1


class FakeProbeUser32:
    def __init__(self, hook=0x3333):
        self.hook = hook
        self.installed = 0
        self.removed = []

    def MsgWaitForMultipleObjects(self, count, handles, wait_all, timeout_ms, mask):
        return WAIT_TIMEOUT

    def PeekMessageW(self, message, window, low, high, remove):
        return 0

    def SetWindowsHookExW(self, window, callback, module, thread_id):
        self.installed += 1
        return self.hook

    def UnhookWindowsHookEx(self, hook):
        self.removed.append(hook)
        return True


def test_a_probe_the_hook_calls_keeps_the_hook_armed(monkeypatch):
    tap = make_tap()
    tap.hook = 0xAAAA
    fake = FakeProbeUser32()
    monkeypatch.setattr(panel_mouse_windows, "user32", fake)

    def probe():
        tap.seen_count += 1
        return True

    monkeypatch.setattr(panel_mouse_windows, "probe_input", probe)

    tap.check_alive(wintypes.MSG())

    assert fake.removed == []
    assert fake.installed == 0
    assert tap.hook == 0xAAAA


def test_a_probe_the_hook_never_sees_arms_the_hook_again(monkeypatch):
    tap = make_tap()
    tap.hook = 0xAAAA
    fake = FakeProbeUser32(hook=0xBBBB)
    monkeypatch.setattr(panel_mouse_windows, "user32", fake)
    monkeypatch.setattr(panel_mouse_windows, "probe_input", lambda: True)
    monkeypatch.setattr(panel_mouse_windows, "PROBE_WAIT_S", 0.02)

    tap.check_alive(wintypes.MSG())

    assert fake.removed == [0xAAAA]
    assert fake.installed == 1
    assert tap.hook == 0xBBBB


def test_a_hook_that_cannot_be_armed_again_reports_a_failure(monkeypatch):
    failures = []
    tap = make_tap(failures=failures)
    tap.hook = 0xAAAA
    fake = FakeProbeUser32(hook=None)
    monkeypatch.setattr(panel_mouse_windows, "user32", fake)
    monkeypatch.setattr(panel_mouse_windows, "probe_input", lambda: True)
    monkeypatch.setattr(panel_mouse_windows, "PROBE_WAIT_S", 0.02)

    tap.check_alive(wintypes.MSG())

    assert fake.removed == [0xAAAA]
    assert tap.hook is None
    assert len(failures) == 1
    assert "refused the mouse hook" in str(failures[0])


def test_a_probe_that_cannot_be_sent_keeps_the_hook_armed(monkeypatch):
    tap = make_tap()
    tap.hook = 0xAAAA
    fake = FakeProbeUser32()
    monkeypatch.setattr(panel_mouse_windows, "user32", fake)
    monkeypatch.setattr(panel_mouse_windows, "probe_input", lambda: False)

    tap.check_alive(wintypes.MSG())

    assert fake.removed == []
    assert fake.installed == 0
    assert tap.hook == 0xAAAA


def test_a_stopped_tap_is_not_probed(monkeypatch):
    tap = make_tap()
    tap.hook = 0xAAAA
    tap.stopped = True
    probes = []
    monkeypatch.setattr(panel_mouse_windows, "probe_input", lambda: probes.append(True) or True)

    tap.check_alive(wintypes.MSG())

    assert probes == []


def test_a_tap_without_a_hook_is_not_probed(monkeypatch):
    tap = make_tap()
    probes = []
    monkeypatch.setattr(panel_mouse_windows, "probe_input", lambda: probes.append(True) or True)

    tap.check_alive(wintypes.MSG())

    assert probes == []


def test_probe_coordinates_cover_the_virtual_screen(monkeypatch):
    class Metrics:
        def GetSystemMetrics(self, index):
            return {76: 0, 78: 2560, 77: 500, 79: 1440}[index]

    monkeypatch.setattr(panel_mouse_windows, "user32", Metrics())

    assert panel_mouse_windows.probe_axis(0, 76, 78) == 0
    assert panel_mouse_windows.probe_axis(2559, 76, 78) == 65535
    assert panel_mouse_windows.probe_axis(1279, 76, 78) == round(1279 * 65535 / 2559)
    assert panel_mouse_windows.probe_axis(500, 77, 79) == 0
    assert panel_mouse_windows.probe_axis(1939, 77, 79) == 65535


class FakeScreen:
    def __init__(self, name, rect, scale):
        self._name = name
        self._rect = rect
        self._scale = scale

    def name(self):
        return self._name

    def geometry(self):
        return self._rect

    def devicePixelRatio(self):
        return self._scale


def test_the_screen_mapping_converts_between_logical_and_physical_points():
    screen = FakeScreen("FAKE", QRect(100, 50, 1280, 720), 1.5)
    mapping = ScreenMapping(screen, (100, 50, 1920, 1080))

    assert mapping.to_physical(QPointF(110, 70)) == QPointF(115, 80)
    assert mapping.to_logical(115, 80) == QPointF(110, 70)
    assert mapping.to_physical_rect(QRectF(100, 50, 100, 50)) == QRectF(100, 50, 150, 75)


def test_a_second_screen_keeps_its_own_origin_and_scale():
    screen = FakeScreen("SECOND", QRect(2560, 0, 1280, 720), 1.5)
    mapping = ScreenMapping(screen, (2560, 0, 1920, 1080))

    assert mapping.to_logical(2560 + 15, 30) == QPointF(2570, 20)
    assert mapping.to_physical(QPointF(2570, 20)) == QPointF(2575, 30)


def test_a_screen_whose_logical_origin_differs_from_its_native_origin_keeps_its_offset():
    screen = FakeScreen("SECOND", QRect(1707, 0, 1280, 720), 1.5)
    mapping = ScreenMapping(screen, (2560, 0, 1920, 1080))

    assert mapping.to_physical(QPointF(1717, 20)) == QPointF(2575, 30)
    assert mapping.to_logical(2575, 30) == QPointF(1717, 20)


def test_a_screen_that_windows_does_not_list_maps_to_itself():
    mapping = ScreenMapping(FakeScreen("OTHER", QRect(0, 0, 800, 600), 2.0))

    assert mapping.to_physical(QPointF(10, 20)) == QPointF(10, 20)
    assert mapping.to_logical(10, 20) == QPointF(10, 20)


class FakeWindowHandle:
    def __init__(self, handle):
        self.handle = handle

    def winId(self):
        return self.handle


class FakeMonitorUser32:
    def __init__(self, handle=0x2222):
        self.handle = handle
        self.asked = []
        self.bounds = wintypes.RECT(0, 0, 0, 0)

    def MonitorFromWindow(self, window, flag):
        self.asked.append((window, flag))
        return self.handle

    def GetMonitorInfoW(self, handle, pointer):
        pointer._obj.rcMonitor = self.bounds
        return True


def test_the_monitor_rect_comes_from_the_monitor_of_the_panel_window(monkeypatch):
    fake = FakeMonitorUser32()
    fake.bounds = wintypes.RECT(2560, 0, 4480, 1080)
    monkeypatch.setattr(panel_mouse_windows, "user32", fake)

    rect = monitor_rect(FakeWindowHandle(0x1234))

    assert fake.asked == [(0x1234, MONITOR_DEFAULTTONEAREST)]
    assert rect == (2560, 0, 1920, 1080)


def test_a_window_on_no_monitor_has_no_monitor_rect(monkeypatch):
    monkeypatch.setattr(panel_mouse_windows, "user32", FakeMonitorUser32(handle=None))

    assert monitor_rect(FakeWindowHandle(0x1234)) is None


def test_a_hidden_panel_has_no_physical_shape():
    assert physical_shape(HIDDEN_PANEL, None) is HIDDEN_PANEL


class FakeTap:
    def __init__(self, own_pid, board, deliver, on_failure):
        self.own_pid = own_pid
        self.board = board
        self.deliver = deliver
        self.on_failure = on_failure
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


@pytest.fixture
def panel(qapp):
    created = Panel()
    created.show()
    yield created
    created.close()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture
def panel_mouse(panel):
    made = WindowsPanelMouse(panel.input_window, OWN_PID, FakeTap)
    made.start()
    yield made
    made.close()


def find_item(window, name):
    pending = [window.contentItem()]
    while pending:
        item = pending.pop()
        if item.objectName() == name:
            return item
        pending.extend(item.childItems())
    raise LookupError(name)


def global_center(window, item):
    local = item.mapToScene(item.boundingRect().center())
    return (window.x() + local.x(), window.y() + local.y())


def user(kind, at, button=MouseButton.LEFT):
    return MouseInput(kind, at[0], at[1], from_this_app=False, button=button)


def test_the_panel_mouse_publishes_the_physical_shape(panel_mouse):
    assert panel_mouse.tap.started
    assert panel_mouse.tap.own_pid == OWN_PID
    assert panel_mouse.board.current() == physical_shape(
        read_panel_shape(panel_mouse.window), panel_mouse.window
    )


def test_the_panel_mouse_stops_the_tap_on_close(panel):
    made = WindowsPanelMouse(panel.input_window, OWN_PID, FakeTap)
    made.start()

    made.close()

    assert made.tap.stopped


def test_a_handed_over_click_on_the_orb_toggles_listening(qtbot, panel, panel_mouse):
    window = panel.input_window
    orb = global_center(window, find_item(window, "orb"))

    with qtbot.waitSignal(panel.toggle_requested, timeout=2000):
        panel_mouse.hand_over(user(MouseKind.PRESS, orb), Route.TAKE)
        panel_mouse.hand_over(user(MouseKind.RELEASE, orb), Route.TAKE)


def test_a_handed_over_right_click_on_the_orb_opens_the_menu(qtbot, panel, panel_mouse):
    window = panel.input_window
    orb = global_center(window, find_item(window, "orb"))

    panel_mouse.hand_over(user(MouseKind.PRESS, orb, MouseButton.RIGHT), Route.TAKE)
    panel_mouse.hand_over(user(MouseKind.RELEASE, orb, MouseButton.RIGHT), Route.TAKE)

    assert window.property("menuOpen")


def test_the_input_window_never_takes_native_mouse_events(panel):
    window = panel.input_window
    assert isinstance(window, QQuickWindow)

    assert window.flags() & Qt.WindowType.WindowTransparentForInput
    window.setProperty("typing", True)
    assert window.flags() & Qt.WindowType.WindowTransparentForInput
    assert not window.flags() & Qt.WindowType.WindowDoesNotAcceptFocus
    window.setProperty("typing", False)
    assert window.flags() & Qt.WindowType.WindowDoesNotAcceptFocus

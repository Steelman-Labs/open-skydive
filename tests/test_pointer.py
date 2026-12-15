import threading

import pytest
from vla_client.screen import MouseCommand, ScreenPoint
from vla_protocol import Rect

from open_skydive.pointer import Attempt, PointerDesktop

TOOL_AREA = Rect(892, 916, 43, 48)


class RecordingDesktop:
    def __init__(self):
        self.applied = []

    def apply(self, command):
        self.applied.append(command)


def attempting_desktop():
    source = RecordingDesktop()
    desktop = PointerDesktop(source)
    desktop.attempt = Attempt(threading.Event(), 10.0, TOOL_AREA)
    return source, desktop


def press_at(x, y):
    return MouseCommand(ScreenPoint(x, y), True, False, 0)


def test_a_press_on_the_tool_inside_the_area_reaches_the_mouse():
    source, desktop = attempting_desktop()

    desktop.apply(press_at(913, 939))

    assert source.applied == [press_at(913, 939)]
    assert desktop.attempt.details() == "left press at (913, 939)"


def test_a_press_on_the_neighbouring_tool_is_refused_and_names_where_it_went():
    source, desktop = attempting_desktop()

    with pytest.raises(ValueError, match=r"pressed at \(673, 930\)") as refused:
        desktop.apply(press_at(673, 930))

    assert "x=892, y=916, w=43, h=48" in str(refused.value)
    assert source.applied == []
    assert desktop.attempt.details() == ""


def test_a_move_outside_the_area_without_a_button_is_allowed():
    source, desktop = attempting_desktop()

    desktop.apply(MouseCommand(ScreenPoint(673, 930), False, False, 0))

    assert len(source.applied) == 1

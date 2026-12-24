import sys
import time

import pytest
from dexter_client import MouseButton, Press, ScreenPoint

from open_skydive.session_record import SessionRecord, TaskRecord

if sys.platform == "win32":
    collect_ignore = [
        "adapters/test_mac.py",
        "adapters/test_panel_mouse_mac.py",
        "test_bundle.py",
        "test_signing.py",
    ]
else:
    collect_ignore = [
        "adapters/test_windows.py",
        "adapters/test_panel_mouse_windows.py",
        "test_bundle_windows.py",
    ]


@pytest.fixture
def task_record(tmp_path):
    return TaskRecord(SessionRecord(tmp_path / "session", {}, time.time), "task-1")


@pytest.fixture
def pointer_input():
    def enable(thin):
        thin.end_presses = (Press(ScreenPoint(120, 80), MouseButton.LEFT),)

    return enable

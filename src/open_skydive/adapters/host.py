import sys

if sys.platform == "win32":
    from open_skydive.adapters.windows import (
        FocusError,
        InputMonitoringMissing,
        name_process,
        open_text_file,
    )
    from open_skydive.adapters.windows import (
        Windows as Host,
    )
else:
    from open_skydive.adapters.mac import (
        FocusError,
        InputMonitoringMissing,
        name_process,
        open_text_file,
    )
    from open_skydive.adapters.mac import (
        Mac as Host,
    )

__all__ = ["FocusError", "Host", "InputMonitoringMissing", "name_process", "open_text_file"]

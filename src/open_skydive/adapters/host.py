import sys

if sys.platform == "win32":
    from open_skydive.adapters.windows import (
        FocusError as FocusError,
    )
    from open_skydive.adapters.windows import (
        InputMonitoringMissing as InputMonitoringMissing,
    )
    from open_skydive.adapters.windows import (
        Windows,
    )
    from open_skydive.adapters.windows import (
        name_process as name_process,
    )
    from open_skydive.adapters.windows import (
        open_text_file as open_text_file,
    )

    Host = Windows
else:
    from open_skydive.adapters.mac import (
        FocusError as FocusError,
    )
    from open_skydive.adapters.mac import (
        InputMonitoringMissing as InputMonitoringMissing,
    )
    from open_skydive.adapters.mac import (
        Mac,
    )
    from open_skydive.adapters.mac import (
        name_process as name_process,
    )
    from open_skydive.adapters.mac import (
        open_text_file as open_text_file,
    )

    Host = Mac

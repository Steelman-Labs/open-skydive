import errno
import sys
import tempfile
from pathlib import Path
from typing import IO

LOCK_NAME = "OpenSkydive.lock"

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


class AlreadyRunning(RuntimeError):
    pass


def default_lock_path() -> Path:
    return Path(tempfile.gettempdir()) / LOCK_NAME


def hold_single_instance(path: Path) -> IO[str]:
    file = path.open("a")
    try:
        lock(file)
    except AlreadyRunning:
        file.close()
        raise
    return file


def lock(file: IO[str]) -> None:
    if sys.platform == "win32":
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EDEADLOCK):
                raise
            raise AlreadyRunning("OpenSkydive is already running.") from error
        return
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise AlreadyRunning("OpenSkydive is already running.") from error

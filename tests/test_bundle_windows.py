import base64
import os
import subprocess
import sys
from pathlib import Path

from click.testing import CliRunner
from PIL import Image

import open_skydive.bundle_windows as bundle_windows
from open_skydive import bundle as bundle_module
from open_skydive.bundle_windows import (
    APP_NAME,
    ICON_SIZES,
    build_bundle,
    find_checkout_root,
    start_menu_programs,
    write_icon,
    write_launcher,
    write_shortcut,
)


def read_shortcut(shortcut: Path) -> list[str]:
    script = (
        f"$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut("
        f"{bundle_windows.quote(str(shortcut))})\n"
        "Write-Output $shortcut.TargetPath\n"
        "Write-Output $shortcut.Arguments\n"
        "Write-Output $shortcut.WorkingDirectory\n"
        "Write-Output $shortcut.IconLocation\n"
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.splitlines()


def test_the_shortcut_launches_pythonw_with_the_launcher(tmp_path: Path) -> None:
    shortcut = tmp_path / "OpenSkydive.lnk"
    pythonw = find_checkout_root() / ".venv" / "Scripts" / "pythonw.exe"
    launcher = tmp_path / "OpenSkydive" / "launcher.pyw"
    launcher.parent.mkdir()
    launcher.write_text("", encoding="utf-8")
    icon = tmp_path / "OpenSkydive" / "OpenSkydive.ico"
    icon.write_bytes(b"")

    write_shortcut(shortcut, pythonw, launcher, tmp_path, icon)

    target, arguments, working_directory, icon_location = read_shortcut(shortcut)
    assert target.lower() == str(pythonw).lower()
    assert arguments == f'"{launcher}"'
    assert working_directory.lower() == str(tmp_path).lower()
    assert icon_location.lower() == f"{icon},0".lower()


def test_the_shortcut_keeps_a_checkout_path_with_an_apostrophe(tmp_path: Path) -> None:
    checkout = tmp_path / "O'Brien's checkout"
    checkout.mkdir()
    shortcut = tmp_path / "OpenSkydive.lnk"
    pythonw = find_checkout_root() / ".venv" / "Scripts" / "pythonw.exe"
    launcher = checkout / "launcher.pyw"
    launcher.write_text("", encoding="utf-8")
    icon = checkout / "OpenSkydive.ico"
    icon.write_bytes(b"")

    write_shortcut(shortcut, pythonw, launcher, checkout, icon)

    assert read_shortcut(shortcut)[2] == str(checkout)


def test_the_launcher_runs_the_app_from_the_checkout_and_logs_to_local_app_data(
    tmp_path: Path,
) -> None:
    checkout = tmp_path / "checkout"
    package = checkout / "open_skydive"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "app.py").write_text(
        "import os\n"
        "import sys\n"
        "def main():\n"
        "    print('cwd', os.getcwd())\n"
        "    print('argv', sys.argv)\n"
        "    sys.exit(3)\n",
        encoding="utf-8",
    )
    launcher = tmp_path / "OpenSkydive" / "launcher.pyw"
    launcher.parent.mkdir()
    write_launcher(launcher, checkout)
    local = tmp_path / "local"

    done = subprocess.run(
        [sys.executable, str(launcher)],
        env={**os.environ, "LOCALAPPDATA": str(local), "PYTHONPATH": str(checkout)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 3, done.stderr
    log = (local / "OpenSkydive" / "OpenSkydive.log").read_text(encoding="utf-8")
    assert f"cwd {checkout.resolve()}" in log
    assert f"argv [{str(launcher)!r}]" in log


def test_the_icon_holds_every_size_around_the_orb(tmp_path: Path) -> None:
    icon = tmp_path / "OpenSkydive.ico"

    write_icon(icon)

    with Image.open(icon) as image:
        assert image.ico.sizes() == {(size, size) for size in ICON_SIZES}
        image.load()
        orb = image.convert("RGBA")
        assert orb.getpixel((0, 0))[3] == 0
        assert orb.getpixel((orb.width // 2, orb.height // 2)) == (10, 132, 255, 255)


def test_build_bundle_writes_the_launcher_icon_and_shortcut(tmp_path: Path, monkeypatch) -> None:
    calls = []

    def record(path, pythonw, launcher, checkout, icon):
        calls.append((path, pythonw, launcher, checkout, icon))

    monkeypatch.setattr(bundle_windows, "write_shortcut", record)

    shortcut = build_bundle(tmp_path)

    checkout = find_checkout_root()
    folder = tmp_path / APP_NAME
    launcher = folder / "launcher.pyw"
    icon = folder / "OpenSkydive.ico"
    assert shortcut == tmp_path / "OpenSkydive.lnk"
    assert launcher.is_file()
    assert icon.is_file()
    assert calls == [
        (shortcut, checkout / ".venv" / "Scripts" / "pythonw.exe", launcher, checkout, icon)
    ]


def test_rebuild_replaces_the_bundle_folder(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(bundle_windows, "write_shortcut", lambda *args: None)
    shortcut = build_bundle(tmp_path)
    stale = tmp_path / APP_NAME / "stale.txt"
    stale.write_text("old", encoding="utf-8")

    assert build_bundle(tmp_path) == shortcut
    assert not stale.exists()


def test_the_default_target_dir_is_the_start_menu_programs_folder(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))

    assert start_menu_programs() == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def test_the_windows_command_builds_the_shortcut(tmp_path: Path) -> None:
    result = CliRunner().invoke(bundle_windows.main, ["--target-dir", str(tmp_path)])

    assert result.exit_code == 0, result.output
    shortcut = tmp_path / "OpenSkydive.lnk"
    assert shortcut.is_file()
    assert result.output.strip() == str(shortcut)


def test_the_bundle_command_builds_a_windows_shortcut(tmp_path: Path, monkeypatch) -> None:
    targets = []

    def record(target):
        targets.append(target)
        return tmp_path / "OpenSkydive.lnk"

    monkeypatch.setattr(bundle_module.bundle_windows, "build_bundle", record)

    result = CliRunner().invoke(bundle_module.main, ["--target-dir", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert targets == [tmp_path]
    assert result.output.strip() == str(tmp_path / "OpenSkydive.lnk")


def test_the_bundle_command_defaults_to_the_start_menu_programs_folder(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    targets = []
    monkeypatch.setattr(
        bundle_module.bundle_windows,
        "build_bundle",
        lambda target: targets.append(target) or tmp_path / "OpenSkydive.lnk",
    )

    result = CliRunner().invoke(bundle_module.main, [])

    assert result.exit_code == 0, result.output
    assert targets == [tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"]

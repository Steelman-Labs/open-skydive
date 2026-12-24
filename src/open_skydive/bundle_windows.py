import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

import click
from PIL import Image, ImageDraw

APP_NAME = "OpenSkydive"
ORB_COLOR = (10, 132, 255, 255)
ICON_MARGIN = 0.1
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
SHORTCUT_DESCRIPTION = "OpenSkydive: voice control for your PC"
LAUNCHER_SOURCE = """import os
import sys
from pathlib import Path

CHECKOUT = Path({checkout})
LOG = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
LOG = LOG / "OpenSkydive" / "OpenSkydive.log"


def main() -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    os.chdir(CHECKOUT)
    with LOG.open("a", encoding="utf-8") as log:
        sys.stdout = log
        sys.stderr = log
        from open_skydive.app import main as app_main

        sys.exit(app_main())


if __name__ == "__main__":
    main()
"""
SHORTCUT_SCRIPT = """$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut({shortcut})
$shortcut.TargetPath = {target}
$shortcut.Arguments = {arguments}
$shortcut.WorkingDirectory = {working_directory}
$shortcut.IconLocation = {icon}
$shortcut.Description = {description}
$shortcut.Save()
"""


def find_checkout_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    raise FileNotFoundError("no pyproject.toml above open_skydive.bundle_windows")


def start_menu_programs() -> Path:
    appdata = os.environ.get("APPDATA")
    root = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return root / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def build_bundle(target_dir: Path) -> Path:
    checkout = find_checkout_root()
    pythonw = checkout / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.is_file():
        raise FileNotFoundError(f"{pythonw} is missing, run uv sync first")
    folder = target_dir / APP_NAME
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    launcher = folder / "launcher.pyw"
    write_launcher(launcher, checkout)
    icon = folder / f"{APP_NAME}.ico"
    write_icon(icon)
    shortcut = target_dir / f"{APP_NAME}.lnk"
    write_shortcut(shortcut, pythonw, launcher, checkout, icon)
    return shortcut


def write_launcher(path: Path, checkout: Path) -> None:
    path.write_text(LAUNCHER_SOURCE.format(checkout=json.dumps(str(checkout))), encoding="utf-8")


def render_orb(size: int) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = size * ICON_MARGIN
    draw.ellipse((margin, margin, size - margin - 1, size - margin - 1), fill=ORB_COLOR)
    return image


def write_icon(path: Path) -> None:
    render_orb(max(ICON_SIZES)).save(
        path, format="ICO", sizes=[(size, size) for size in ICON_SIZES]
    )


def quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def write_shortcut(path: Path, pythonw: Path, launcher: Path, checkout: Path, icon: Path) -> None:
    script = SHORTCUT_SCRIPT.format(
        shortcut=quote(str(path)),
        target=quote(str(pythonw)),
        arguments=quote(f'"{launcher}"'),
        working_directory=quote(str(checkout)),
        icon=quote(f"{icon},0"),
        description=quote(SHORTCUT_DESCRIPTION),
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    run_tool(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded])


def run_tool(command: list[str]) -> None:
    subprocess.run(command, check=True, capture_output=True, text=True)


@click.command()
@click.option(
    "--target-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Folder that receives the shortcut. Defaults to the Start Menu Programs folder.",
)
def main(target_dir: Path | None) -> None:
    target = start_menu_programs() if target_dir is None else target_dir
    click.echo(build_bundle(target.expanduser()))


if __name__ == "__main__":
    main()

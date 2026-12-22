import ast
import importlib
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

CHECKOUT = Path(__file__).resolve().parents[1]
PRIVATE_PACKAGES = ["steel_agent", "steel_vla_client", "steel_vla_protocol", "agent_protocol"]
MACOS = sys.platform == "darwin"

if MACOS:
    ADAPTER_PACKAGE = ("dexter_adapter_mac", "dexter/src/adapters/mac")
    ADAPTER_CLASS = "MacAdapter"
    SHARED_SPEECH_MODULES = ["parakeet_mlx", "mlx.core"]
    DEXTER_PUBLIC_PACKAGES = ("dexter_client", "dexter_adapter_mac")
else:
    ADAPTER_PACKAGE = ("dexter_adapter_windows", "dexter/src/adapters/windows")
    ADAPTER_CLASS = "WindowsAdapter"
    SHARED_SPEECH_MODULES = ["onnx_asr", "onnxruntime"]
    DEXTER_PUBLIC_PACKAGES = ("dexter_client", "dexter_adapter_windows")


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("dexter_client", "dexter/src/client"),
        ("vla_client", "dexter/src/interfaces"),
        ("vla_protocol", "dexter/src/interfaces"),
        ADAPTER_PACKAGE,
    ],
)
def test_dexter_packages_load_from_this_checkouts_submodule(module, source):
    loaded = importlib.import_module(module)
    assert Path(loaded.__file__).resolve().is_relative_to(CHECKOUT / source)


def test_the_platform_adapter_and_client_entry_points_import():
    adapter = importlib.import_module(ADAPTER_PACKAGE[0])
    client = importlib.import_module("dexter_client")

    assert callable(client.connect)
    assert callable(getattr(adapter, ADAPTER_CLASS))


@pytest.mark.parametrize(
    "module",
    [
        "PySide6.QtQuick",
        "PySide6.QtMultimedia",
        *SHARED_SPEECH_MODULES,
        "webrtcvad",
        "numpy",
        "httpx",
    ],
)
def test_shared_app_dependencies_import(module):
    importlib.import_module(module)


@pytest.mark.parametrize("module", PRIVATE_PACKAGES)
def test_private_steelman_packages_are_not_installed(module):
    assert importlib.util.find_spec(module) is None


def test_the_base_app_loads_no_optional_speech_library():
    script = (
        "import importlib, sys\n"
        "import open_skydive.app\n"
        "from open_skydive.voice.backends import BACKENDS\n"
        "importlib.import_module(BACKENDS['parakeet'].module)\n"
        "print(sorted({'torch', 'gigaam', 'mlx_whisper', 'faster_whisper'} & set(sys.modules)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


def dexter_submodule_imports(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        found += [n for n in names if n.split(".")[0] in DEXTER_PUBLIC_PACKAGES and "." in n]
    return found


def test_the_app_imports_dexter_packages_only_at_their_top_level():
    offenders = {
        str(path.relative_to(CHECKOUT)): names
        for path in (CHECKOUT / "src").rglob("*.py")
        if (names := dexter_submodule_imports(path))
    }
    assert offenders == {}

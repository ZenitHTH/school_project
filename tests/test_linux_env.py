import os
import sys
from apps.common_linux_env import setup_linux_runtime_env


def test_setup_linux_runtime_env_frozen(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("SMTE_SOFTWARE_RENDER", raising=False)
    monkeypatch.delenv("GIO_MODULE_DIR", raising=False)
    monkeypatch.delenv("LIBGL_ALWAYS_SOFTWARE", raising=False)
    monkeypatch.delenv("QT_QUICK_BACKEND", raising=False)

    setup_linux_runtime_env()

    assert os.environ.get("GIO_MODULE_DIR") == ""
    assert os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1"
    assert os.environ.get("QT_QUICK_BACKEND") == "software"


def test_setup_linux_runtime_env_not_frozen(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    if hasattr(sys, "frozen"):
        monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("SMTE_SOFTWARE_RENDER", raising=False)
    monkeypatch.delenv("GIO_MODULE_DIR", raising=False)
    monkeypatch.delenv("LIBGL_ALWAYS_SOFTWARE", raising=False)
    monkeypatch.delenv("QT_QUICK_BACKEND", raising=False)

    setup_linux_runtime_env()

    assert "GIO_MODULE_DIR" not in os.environ
    assert os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1"
    assert os.environ.get("QT_QUICK_BACKEND") == "software"


def test_setup_linux_runtime_env_preserves_custom_software_flag(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("SMTE_SOFTWARE_RENDER", raising=False)
    monkeypatch.setenv("LIBGL_ALWAYS_SOFTWARE", "0")
    monkeypatch.setenv("QT_QUICK_BACKEND", "rhi")

    setup_linux_runtime_env()

    assert os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "0"
    assert os.environ.get("QT_QUICK_BACKEND") == "rhi"


def test_setup_linux_runtime_env_desktop_does_not_force_software(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("SMTE_SOFTWARE_RENDER", raising=False)
    monkeypatch.delenv("LIBGL_ALWAYS_SOFTWARE", raising=False)
    monkeypatch.delenv("QT_QUICK_BACKEND", raising=False)

    setup_linux_runtime_env()

    assert "LIBGL_ALWAYS_SOFTWARE" not in os.environ
    assert "QT_QUICK_BACKEND" not in os.environ


def test_setup_linux_runtime_env_non_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("GIO_MODULE_DIR", raising=False)
    monkeypatch.delenv("LIBGL_ALWAYS_SOFTWARE", raising=False)
    monkeypatch.delenv("QT_QUICK_BACKEND", raising=False)

    setup_linux_runtime_env()

    assert "GIO_MODULE_DIR" not in os.environ
    assert "LIBGL_ALWAYS_SOFTWARE" not in os.environ
    assert "QT_QUICK_BACKEND" not in os.environ


def test_entrypoints_import_and_invoke_sanitizer():
    import ast
    from pathlib import Path

    entrypoints = [
        ("apps/librarian_management_app/main.py", "_run_gui_mode"),
        ("apps/student_management_app/main.py", "_run_gui_mode"),
        ("apps/booth_app/main.py", "_run_qt_app"),
    ]
    for rel_path, fn_name in entrypoints:
        tree = ast.parse(Path(rel_path).read_text(encoding="utf-8"), filename=rel_path)
        fn = next(
            (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == fn_name),
            None,
        )
        assert fn is not None, f"{fn_name} missing in {rel_path}"
        calls = [
            node.func.id
            for node in ast.walk(fn)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        ]
        assert "setup_linux_runtime_env" in calls, (
            f"{rel_path}:{fn_name} does not call setup_linux_runtime_env()"
        )


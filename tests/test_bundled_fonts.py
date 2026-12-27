"""
tests/test_bundled_fonts.py
Tests bundled font assets, QFontDatabase registration, and packaging specs.
"""
import os
import sys
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QGuiApplication, QFont
from core.shared.mock_qt import get_bundled_fonts_dir, register_bundled_fonts


@pytest.fixture(scope="session")
def qapp():
    return QGuiApplication.instance() or QGuiApplication(sys.argv)


def test_bundled_fonts_directory_contains_font_files():
    font_dir = get_bundled_fonts_dir()
    assert os.path.isdir(font_dir)
    files = os.listdir(font_dir)
    required = [
        "NotoSansThai-Regular.ttf",
        "NotoSansThai-Bold.ttf",
        "THSarabunNew.ttf",
        "THSarabunNew-Bold.ttf",
        "THSarabun.ttf",
        "THSarabun-Bold.ttf",
        "Tahoma.ttf",
        "Tahoma-Bold.ttf",
        "SukhumvitSet.ttc",
    ]
    for req in required:
        assert req in files, f"Missing required font: {req}"


def test_register_bundled_fonts_loads_families(qapp):
    families = register_bundled_fonts()
    assert len(families) > 0
    for expected in ("Noto Sans Thai", "TH Sarabun New", "Tahoma"):
        assert any(expected in f for f in families), f"Missing font family: {expected}"
    noto_sub = [s.lower() for s in QFont.substitutes("Noto Sans")]
    assert any("noto sans thai" in s for s in noto_sub)


def test_packaging_specs_include_fonts_and_scripts():
    specs = [
        "packaging/librarian_management.spec",
        "packaging/student_management.spec",
        "packaging/booth_app.spec",
    ]
    for spec in specs:
        with open(spec, "r", encoding="utf-8") as f:
            content = f.read()
        assert "apps/common_qml/fonts" in content, f"Missing fonts in {spec}"
        assert "apps/common_qml/*.js" in content, f"Missing js in {spec}"

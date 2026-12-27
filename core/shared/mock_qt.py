"""Backward-compatible re-export shim for core.shared.qt_compat."""

from core.shared.qt_compat import (  # noqa: F401
    HAVE_QT,
    NUMERIC_KEYS,
    QObject,
    Signal,
    Slot,
    _LOADED_FONTS,
    _LOADED_FONT_FILES,
    _SUBSTITUTIONS_CONFIGURED,
    _load_font_files,
    _sanitize_for_qml,
    _setup_font_substitutions,
    apply_app_icon,
    apply_qt_app_font,
    get_bundled_fonts_dir,
    normalize_file_path,
    register_bundled_fonts,
    register_startup_fonts,
)

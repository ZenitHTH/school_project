import importlib.util
import logging
import os
import sys

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from apps.common_linux_env import setup_linux_runtime_env

import json
from core.shared.version import APP_VERSION
from data.db import get_connection
from data.migrate import apply_migrations
from apps.student_management_app.adapters.student_admin_adapter import StudentAdminAdapter

HAVE_QT = importlib.util.find_spec("PySide6") is not None


def run_cli_first_launch(adapter: StudentAdminAdapter) -> None:
    """Handle first launch interactively in terminal mode."""
    print("=" * 60)
    print("🎓 Student Management System — First Launch Setup")
    print("=" * 60)
    print("No student records found in database.")
    try:
        ans = input("Do you have an xlsx student database file? (y/N): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        ans = "n"
    if ans == "y":
        try:
            path = input("Enter path to xlsx file: ").strip()
        except (EOFError, KeyboardInterrupt):
            path = ""
        if path and os.path.exists(path):
            res = json.loads(adapter.importXlsx(path, force=False, actor="CLI"))
            if res.get("ok"):
                print(f"✓ Imported {res.get('data', {}).get('students', 0)} students successfully.")
            else:
                print(f"✗ Import failed: {res.get('error')}")
        else:
            print("File not found or empty path. Initializing blank database instead.")
            adapter.initializeBlankDatabase("CLI")
    else:
        adapter.initializeBlankDatabase("CLI")
        print("✓ Created blank database following table rules.")


from data.paths import get_default_db_path
from core.shared.app_logging import setup_app_logging

try:
    from core.shared.app_logging import install_qt_logging
except ImportError:  # pragma: no cover - optional until crash-core lands
    def install_qt_logging(engine=None) -> None:
        return None

logger = logging.getLogger("smte.student")


def _run_cli_mode(conn, adapter: StudentAdminAdapter) -> None:
    if adapter.isFirstLaunch():
        if sys.stdin.isatty() and "--cli" in sys.argv:
            run_cli_first_launch(adapter)
        else:
            adapter.initializeBlankDatabase("CLI")
    print("[Student Management] Running in CLI mode.")
    res = adapter.searchStudents("")
    print(f"Students in database: {len(json.loads(res))}")
    conn.close()


def _resolve_qml_paths():
    if getattr(sys, "frozen", False):
        common_dir = os.path.join(sys._MEIPASS, "apps", "common_qml")
        qml_dir = os.path.join(sys._MEIPASS, "apps", "student_management_app", "qml")
    else:
        base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        common_dir = os.path.join(base, "common_qml")
        qml_dir = os.path.join(os.path.dirname(__file__), "qml")
    return common_dir, os.path.join(qml_dir, "Main.qml")


def _create_qt_app():
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle
    from core.shared.mock_qt import apply_app_icon, register_startup_fonts

    QQuickStyle.setStyle("Fusion")
    app = QGuiApplication(sys.argv)
    app.setApplicationVersion(APP_VERSION)
    apply_app_icon(app, "studentmanagement")
    register_startup_fonts()
    return app


def _run_gui_mode(conn, adapter: StudentAdminAdapter) -> int:
    setup_linux_runtime_env()
    from PySide6.QtQml import QQmlApplicationEngine

    app = _create_qt_app()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("studentAdmin", adapter)
    engine.rootContext().setContextProperty("searchStudents", adapter.searchStudents)
    common_dir, qml_file = _resolve_qml_paths()
    engine.addImportPath(common_dir)
    engine.addImportPath(os.path.dirname(common_dir))
    install_qt_logging(engine)
    engine.load(qml_file)
    if not engine.rootObjects():
        logger.critical("Failed to load QML root object from %s", qml_file)
        return -1
    return app.exec()


def _launch_app() -> None:
    default_path = str(get_default_db_path("SMTE-StudentManagement", "student.sqlite"))
    db_path = os.environ.get("STUDENT_DB_PATH", default_path)
    pin = os.environ.get("STUDENT_DB_PIN", "123456")
    conn = get_connection(db_path, pin=pin)
    apply_migrations(conn, db_path=db_path)
    adapter = StudentAdminAdapter(conn)
    if "--cli" in sys.argv or not HAVE_QT:
        _run_cli_mode(conn, adapter)
        return
    try:
        sys.exit(_run_gui_mode(conn, adapter))
    finally:
        conn.close()


def main():
    setup_app_logging("SMTE-StudentManagement")
    try:
        _launch_app()
    except SystemExit:
        raise
    except Exception:
        logger.critical("Unhandled fatal error in Student Management main", exc_info=True)
        raise


if __name__ == "__main__":
    main()

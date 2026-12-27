import os
import sqlite3
from typing import List, Optional, Tuple
from urllib.parse import quote
from core.shared.result import Result

GRADE_SHEETS = ["ม.1", "ม.2", "ม.3", "ม.4", "ม.5", "ม.6"]
_MAX_WORKBOOK_XML_BYTES = 10 * 1024 * 1024


def validate_sqlite_file(file_path: str, conn: Optional[sqlite3.Connection] = None) -> Result:
    """Check if sqlite file has expected schema tables and key columns."""
    if not os.path.exists(file_path) and conn is None:
        return Result.fail(f"File not found: {file_path}")

    close_after = False
    if conn is None:
        try:
            uri = f"file:{quote(os.path.abspath(file_path))}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            close_after = True
        except Exception as e:
            return Result.fail(f"Could not open SQLite database: {e}")

    try:
        conn.execute("PRAGMA trusted_schema = OFF;")
        cur = conn.cursor()
        cur.execute("SELECT name, sql FROM sqlite_master WHERE type='table';")
        table_rows = cur.fetchall()
        tables = {
            row[0]
            for row in table_rows
            if not (row[1] or "").lstrip().upper().startswith("CREATE VIRTUAL TABLE")
        }

        required_tables = [
            "students", "enrollments", "room_changes", "transfers_out",
            "transfers_in", "leave_of_absence", "retentions"
        ]
        missing_tables = [t for t in required_tables if t not in tables]
        if missing_tables:
            return Result.fail(
                f"Database doesn't match expected student database — missing table(s): {', '.join(missing_tables)}"
            )

        # Check key columns in students
        cur.execute("PRAGMA table_info(students);")
        student_cols = {row[1] for row in cur.fetchall()}
        if "student_id" not in student_cols or "full_name" not in student_cols:
            return Result.fail("Database 'students' table is missing required columns (student_id, full_name).")

        return Result.success({"tables": list(tables)})
    finally:
        if close_after and conn:
            conn.close()


def validate_xlsx_structure(
    file_path: str,
    require_grade_sheets: bool = True,
    wb_sheet_names: Optional[List[str]] = None,
) -> Result:
    """Validate sheet names and header markers for xlsx roster without full parsing."""
    if not os.path.exists(file_path):
        return Result.fail(f"File not found: {file_path}")

    sheet_names: List[str] = []
    if wb_sheet_names is not None:
        sheet_names = list(wb_sheet_names)
    else:
        # Use openpyxl if available; otherwise inspect sheet names via zipfile
        _openpyxl_ok = False
        try:
            import openpyxl
            _openpyxl_ok = True
        except ImportError:
            pass

        if _openpyxl_ok:
            try:
                wb = openpyxl.load_workbook(file_path, read_only=True)
                try:
                    sheet_names = list(wb.sheetnames)
                finally:
                    wb.close()
            except Exception as e:
                return Result.fail(f"Cannot read file as Excel: {e}")
        else:
            # Fallback to reading xl/workbook.xml from zipfile
            import zipfile
            import xml.etree.ElementTree as ET
            try:
                with zipfile.ZipFile(file_path, "r") as z:
                    info = z.getinfo("xl/workbook.xml")
                    if info.file_size > _MAX_WORKBOOK_XML_BYTES:
                        return Result.fail("Excel workbook.xml exceeds maximum allowed size (10 MB)")
                    with z.open(info) as f:
                        raw_xml = f.read(_MAX_WORKBOOK_XML_BYTES + 1)
                        if len(raw_xml) > _MAX_WORKBOOK_XML_BYTES:
                            return Result.fail("Excel workbook.xml exceeds maximum allowed size (10 MB)")
                        root = ET.fromstring(raw_xml)
                        ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                        sheets_elem = root.find("main:sheets", ns)
                        sheet_names = [s.attrib["name"] for s in sheets_elem] if sheets_elem is not None else []
            except Exception as e:
                return Result.fail(f"Not a valid Excel file or failed to read sheets: {e}")

    # Check required sheets
    if require_grade_sheets:
        stripped_sheets = {s.strip() for s in sheet_names}
        missing_sheets = [s for s in GRADE_SHEETS if s not in stripped_sheets]
        if missing_sheets:
            return Result.fail(
                f"This doesn't look like a student roster file — missing class sheet(s): {', '.join(missing_sheets)}"
            )

    return Result.success({"sheets": sheet_names})


def check_live_data_exists(conn: sqlite3.Connection) -> Tuple[bool, str]:
    """Check if database contains live application data that re-importing would wipe."""
    cur = conn.cursor()

    # Check activity_log
    cur.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='activity_log';")
    if cur.fetchone()[0] > 0:
        cur.execute("SELECT count(*) FROM activity_log;")
        if cur.fetchone()[0] > 0:
            return True, "activity_log contains existing event history"

    # Check books/loans
    cur.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='loans';")
    if cur.fetchone()[0] > 0:
        cur.execute("SELECT count(*) FROM loans;")
        if cur.fetchone()[0] > 0:
            return True, "loans table contains active or past borrowing records"

    return False, ""

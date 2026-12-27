"""Auxiliary worksheet extractors and anomaly checks for school roster workbooks."""
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.importers.roster_parser import clean, clean_national_id, col as _col, normalize_date, to_int

_RETENTION_SHEET_RE = re.compile(r"^รายชื่อไม่ได้เลื่อนชั้นปี(\d{2})$")

TRANSFER_OUT_SHEETS: Tuple[Tuple[str, int], ...] = (
    ("ย้ายออก", 1),
    ("ย้ายออกส่งเขต1", 3),
    ("ย้ายออกส่งเขต (2)", 3),
)


def check_national_id_anomaly(
    nid: Optional[str], student_id: int, sheet: str, nid_owners: Dict[str, int], warnings: List[str],
) -> None:
    """Detect non-digit/shifted or duplicate national_id values across students."""
    if not nid:
        return
    digits = nid.replace("-", "").replace(" ", "")
    if not digits.isdigit():
        warnings.append(f"พบเลขประจำตัวประชาชนผิดรูปแบบ ({nid}) รหัส {student_id} ในชีต {sheet}")
        return
    prev = nid_owners.get(digits)
    if prev is not None and prev != student_id:
        warnings.append(f"พบเลขประจำตัวประชาชนซ้ำ ({nid}) ระหว่างรหัส {prev} และ {student_id} ในชีต {sheet}")
        return
    nid_owners[digits] = student_id


def _parse_transfer_out_row(
    row: Tuple[Any, ...], source_sheet: str, seen_ids: Set[int], nid_owners: Dict[str, int], warnings: List[str],
) -> Optional[Tuple[Dict[str, Any], Tuple[int, Optional[str], Any]]]:
    sid, name = to_int(_col(row, 1)), clean(_col(row, 2))
    if not sid or not name:
        return None
    if sid in seen_ids:
        warnings.append(f"พบรหัสนักเรียนซ้ำในชีต {source_sheet}: {sid}")
    seen_ids.add(sid)
    nid = clean_national_id(_col(row, 3))
    check_national_id_anomaly(nid, sid, source_sheet, nid_owners, warnings)
    rec = {
        "student_id": sid, "room_at_transfer": clean(_col(row, 4)),
        "destination_school": clean(_col(row, 5)), "transfer_date": normalize_date(_col(row, 6)),
        "note": clean(_col(row, 7)), "source_sheet": source_sheet,
    }
    return rec, (sid, nid, name)


def extract_transfers_out(
    ws, source_sheet: str, header_rows: int, seen_ids: Set[int], nid_owners: Dict[str, int], warnings: List[str],
) -> Tuple[List[Dict[str, Any]], List[Tuple[int, Optional[str], Any]]]:
    rows, hints = [], []
    for row in ws.iter_rows(min_row=header_rows + 1, values_only=True):
        parsed = _parse_transfer_out_row(row, source_sheet, seen_ids, nid_owners, warnings)
        if parsed:
            rows.append(parsed[0])
            hints.append(parsed[1])
    return rows, hints


def extract_transfers_in(ws) -> Tuple[List[Dict[str, Any]], List[Tuple[int, Optional[str], Any]]]:
    rows, hints = [], []
    for row in ws.iter_rows(min_row=4, values_only=True):
        old_id, new_id, name = to_int(_col(row, 1)), to_int(_col(row, 2)), clean(_col(row, 3))
        sid = new_id or old_id
        if not sid or not name:
            continue
        hints.append((sid, None, name))
        rows.append({
            "student_id": sid, "old_student_id": old_id, "previous_school": clean(_col(row, 4)),
            "transfer_date": normalize_date(_col(row, 5)), "room": clean(_col(row, 6)), "note": clean(_col(row, 7)),
        })
    return rows, hints


def extract_room_changes(ws, warnings: List[str]) -> Tuple[List[Dict[str, Any]], List[Tuple[int, Optional[str], Any]]]:
    rows, hints, skipped = [], [], 0
    for row in ws.iter_rows(min_row=5, values_only=True):
        sid, name = to_int(_col(row, 1)), clean(_col(row, 2))
        if not sid or not name:
            skipped += 1 if (not sid and name) else 0
            continue
        hints.append((sid, None, name))
        rows.append({
            "student_id": sid, "old_room": clean(_col(row, 3)), "new_room": clean(_col(row, 4)),
            "change_date": normalize_date(_col(row, 5)), "note": clean(_col(row, 6)),
        })
    if skipped:
        warnings.append(f"ข้ามย้ายห้องไม่มีรหัส {skipped} แถว")
    return rows, hints


def extract_leave(
    ws, nid_owners: Dict[str, int], warnings: List[str],
) -> Tuple[List[Dict[str, Any]], List[Tuple[int, Optional[str], Any]]]:
    rows, hints = [], []
    for row in ws.iter_rows(min_row=4, values_only=True):
        sid, name = to_int(_col(row, 1)), clean(_col(row, 2))
        if not sid or not name:
            continue
        nid = clean_national_id(_col(row, 3))
        check_national_id_anomaly(nid, sid, "รายชื่อพักการเรียน", nid_owners, warnings)
        hints.append((sid, nid, name))
        rows.append({
            "student_id": sid, "grade_room_at_leave": clean(_col(row, 4)),
            "leave_date": normalize_date(_col(row, 5)),
            "expected_return_date": normalize_date(_col(row, 7)), "note": clean(_col(row, 6)),
        })
    return rows, hints


def extract_retentions(ws, min_row: int, year: Optional[int], mode: str) -> Tuple[List[Dict[str, Any]], List[Tuple[int, Optional[str], Any]]]:
    rows, hints = [], []
    for row in ws.iter_rows(min_row=min_row, values_only=True):
        sid, name = to_int(_col(row, 1)), clean(_col(row, 2))
        if not sid or not name:
            continue
        hints.append((sid, None, name))
        if mode == "69":
            rows.append({"student_id": sid, "academic_year": year, "old_class": None, "new_class": clean(_col(row, 3)), "entry_date": normalize_date(_col(row, 4)), "note": clean(_col(row, 5))})
        elif mode == "68":
            rows.append({"student_id": sid, "academic_year": year, "old_class": clean(_col(row, 4)), "new_class": clean(_col(row, 5)), "entry_date": None, "note": clean(_col(row, 6))})
        else:
            rows.append({"student_id": sid, "academic_year": None, "old_class": None, "new_class": clean(_col(row, 4)), "entry_date": normalize_date(_col(row, 3)), "note": clean(_col(row, 5))})
    return rows, hints


def extract_all_aux_sheets(wb, nid_owners: Dict[str, int], warnings: List[str]) -> Dict[str, Any]:
    sheet_map: Dict[str, str] = {}
    for s in wb.sheetnames:
        sheet_map.setdefault(s.strip(), s)
    out: Dict[str, List[Any]] = {k: [] for k in ("transfers_out", "transfers_in", "room_changes", "leave_of_absence", "retentions", "hints")}
    seen_out: Set[int] = set()
    for sheet, hdr in TRANSFER_OUT_SHEETS:
        if sheet in sheet_map:
            r, h = extract_transfers_out(wb[sheet_map[sheet]], sheet, hdr, seen_out, nid_owners, warnings)
            out["transfers_out"].extend(r); out["hints"].extend(h)
    for name, fn in [("ย้ายเข้า", extract_transfers_in), ("ย้ายห้อง", lambda ws: extract_room_changes(ws, warnings)), ("รายชื่อพักการเรียน", lambda ws: extract_leave(ws, nid_owners, warnings))]:
        key = {"ย้ายเข้า": "transfers_in", "ย้ายห้อง": "room_changes", "รายชื่อพักการเรียน": "leave_of_absence"}[name]
        if name in sheet_map:
            r, h = fn(wb[sheet_map[name]]); out[key].extend(r); out["hints"].extend(h)
    for name in wb.sheetnames:
        m = _RETENTION_SHEET_RE.match(name.strip())
        if m:
            yy = int(m.group(1))
            yr = 2500 + yy - 543
            m_row, mode = (3, "68") if yy == 68 else (2, "69")
            r, h = extract_retentions(wb[name], m_row, yr, mode)
            out["retentions"].extend(r); out["hints"].extend(h)
    if "นักเรียนม.3ชั้น" in sheet_map:
        r, h = extract_retentions(wb[sheet_map["นักเรียนม.3ชั้น"]], 2, None, "repeat")
        out["retentions"].extend(r); out["hints"].extend(h)
    return out

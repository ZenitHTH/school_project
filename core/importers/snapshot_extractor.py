"""Workbook snapshot extraction with authoritative status/name precedence and anomaly warnings."""
from collections import defaultdict
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.importers.aux_sheet_parser import check_national_id_anomaly, extract_all_aux_sheets
from core.importers.roster_parser import GRADE_SHEETS, iter_grade_rows, split_name

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _resolve_status(
    active_in_latest: bool,
    term_start: Optional[str],
    t_dates: List[Optional[str]],
    l_dates: List[Optional[str]],
) -> str:
    max_t = max((d for d in t_dates if d and _ISO_DATE_RE.match(d)), default="")
    max_l = max((d for d in l_dates if d and _ISO_DATE_RE.match(d)), default="")
    if active_in_latest:
        t_new = bool(term_start and max_t and max_t > term_start)
        l_new = bool(term_start and max_l and max_l > term_start)
        if not t_new and not l_new:
            return "active"
        return "transferred_out" if (t_new and (not l_new or max_t >= max_l)) else "on_leave"
    if t_dates and l_dates:
        return "on_leave" if (max_l and max_t and max_l > max_t) else "transferred_out"
    return "transferred_out" if t_dates else ("on_leave" if l_dates else "active")


def _collect_grade_rows(
    wb, nid_owners: Dict[str, int], warnings: List[str]
) -> Tuple[List[Dict[str, Any]], Set[int], Optional[Tuple[int, int]]]:
    grade_rows, seen_ids = [], set()
    sheet_map: Dict[str, str] = {}
    for s in wb.sheetnames:
        sheet_map.setdefault(s.strip(), s)
    for name in (n for n in GRADE_SHEETS if n in sheet_map):
        for r in iter_grade_rows(wb[sheet_map[name]]):
            sid = r["student_id"]
            if sid in seen_ids:
                warnings.append(f"พบรหัสนักเรียนซ้ำในชีต {name}: {sid}")
            seen_ids.add(sid)
            check_national_id_anomaly(r["national_id"], sid, name, nid_owners, warnings)
            grade_rows.append(r)
    terms = [(r["academic_year"], r["semester"] or 0) for r in grade_rows if r["academic_year"]]
    max_term = max(terms) if terms else None
    active = {r["student_id"] for r in grade_rows} if not max_term else {
        r["student_id"] for r in grade_rows if (r["academic_year"] or max_term[0], r["semester"] or max_term[1]) == max_term
    }
    return grade_rows, active, max_term


def _build_students_map(
    grade_rows: List[Dict[str, Any]], hints: List[Tuple[int, Optional[str], Any]]
) -> Dict[int, Dict[str, Any]]:
    by_id: Dict[int, Dict[str, Any]] = {}
    for r in grade_rows:
        sid = r["student_id"]
        prev_nid = by_id[sid]["national_id"] if sid in by_id else None
        by_id[sid] = {k: r[k] for k in ("student_id", "prefix", "first_name", "last_name", "full_name", "gender")}
        by_id[sid].update({"national_id": r["national_id"] or prev_nid, "status": "active"})
    for sid, nid, raw_name in hints:
        if sid in by_id:
            by_id[sid]["national_id"] = by_id[sid]["national_id"] or nid
            continue
        prefix, first, last, full, gender = split_name(raw_name)
        if full:
            by_id[sid] = {"student_id": sid, "national_id": nid, "prefix": prefix, "first_name": first, "last_name": last, "full_name": full, "gender": gender, "status": "active"}
    return by_id


def _dedupe_enrollments(grade_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen, out = set(), []
    cols = ("student_id", "academic_year", "semester", "grade_level", "room", "track", "seq_no")
    for r in grade_rows:
        key = (r["student_id"], r["academic_year"], r["semester"], r["grade_level"], r["room"])
        if r["grade_level"] and r["room"] is not None and key not in seen:
            seen.add(key)
            out.append({k: r[k] for k in cols})
    return out


def _apply_status_precedence(
    by_id: Dict[int, Dict[str, Any]], active_ids: Set[int], max_term: Optional[Tuple[int, int]], aux: Dict[str, Any]
) -> Tuple[Optional[int], Optional[int]]:
    t_dates, l_dates = defaultdict(list), defaultdict(list)
    for row in aux["transfers_out"]:
        t_dates[row["student_id"]].append(row["transfer_date"])
    for row in aux["leave_of_absence"]:
        l_dates[row["student_id"]].append(row["leave_date"])
    det_yr = max_term[0] if max_term else None
    det_sem = (max_term[1] or 1) if max_term else None
    term_start = f"{det_yr:04d}-11-01" if (det_yr and det_sem == 2) else (f"{det_yr:04d}-05-01" if det_yr else None)
    for sid, stu in by_id.items():
        stu["status"] = _resolve_status(sid in active_ids, term_start, t_dates[sid], l_dates[sid])
    return det_yr, det_sem


def extract_workbook_snapshot(wb) -> Tuple[Dict[str, Any], List[str]]:
    """Parse workbook sheets into normalized snapshot dicts and non-fatal anomaly warnings."""
    warnings: List[str] = []
    nid_owners: Dict[str, int] = {}
    grade_rows, active_ids, max_term = _collect_grade_rows(wb, nid_owners, warnings)
    aux = extract_all_aux_sheets(wb, nid_owners, warnings)
    by_id = _build_students_map(grade_rows, aux["hints"])
    det_yr, det_sem = _apply_status_precedence(by_id, active_ids, max_term, aux)
    return {
        "students": list(by_id.values()), "students_by_id": by_id,
        "enrollments": _dedupe_enrollments(grade_rows),
        "transfers_out": aux["transfers_out"], "transfers_in": aux["transfers_in"],
        "room_changes": aux["room_changes"], "leave_of_absence": aux["leave_of_absence"],
        "retentions": aux["retentions"], "detected_year": det_yr, "detected_semester": det_sem,
    }, warnings

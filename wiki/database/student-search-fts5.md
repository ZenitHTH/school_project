---
owners:
  - core/student/services/search_parser.py
  - data/repositories/student_repo.py
  - data/migrations/0007_trigram_fts.sql
tests:
  - tests/test_search_algorithm.py
  - tests/test_trigram_migration.py
  - tests/test_repositories.py
last_synced: 19061d9
---

# Student Search Algorithm & FTS5 Trigram

Student lookup combines grade/room shorthand parsing (`core/student/services/search_parser.py`) with FTS5 trigram and ID-suffix SQL execution (`data/repositories/student_repo.py`).

---

## 1. Query Parsing (`core/student/services/search_parser.py`)

- `clean_query(text)` collapses internal whitespace and trims.
- `parse_grade_room(query)` matches two regex patterns:
  - `GRADE_WITH_PREFIX_RE = ^ม\.?(\d)(?:[./](\d+))?$` — matches Thai prefix formats like `"ม.1/2"`, `"ม1/2"`, `"ม.1.2"`, or grade-only `"ม.1"`.
  - `GRADE_NO_PREFIX_RE = ^(\d)[./](\d+)$` — matches numeric shorthand like `"1/2"` or `"1.2"`.
  - Returns `(f"ม.{grade}", int(room) if room else None)` or `None`.
- **Note**: Latin prefixes such as `"m.1/2"` are **not** matched by either regex.

---

## 2. FTS5 Trigram Indexing (`data/migrations/0007_trigram_fts.sql`)

Migration `0007` replaced migration `0004`'s multi-column `students_fts` with a trigram-tokenized index on **`full_name` only** (dropping `first_name`, `last_name`, and `national_id` from the FTS index):

```sql
CREATE VIRTUAL TABLE students_fts USING fts5(
    full_name,
    content='students',
    content_rowid='student_id',
    tokenize='trigram'
);
```

Triggers `students_ai`, `students_ad`, and `students_au` keep `students_fts` synchronized with `students`. Trigram tokenization indexes 3-character substrings, supporting mid-word Thai substring matching without a word-segmentation dictionary.

---

## 3. SQL Execution Strategy (`data/repositories/student_repo.py`)

`_build_student_search_clauses(query, grade_level, room, status, include_enrollment_join)` builds shared clauses for both `search_students` and `count_students`:

| Input Form | SQL Strategy | Notes |
|---|---|---|
| Empty query | No text predicate; `ORDER BY s.student_id ASC` | Filters by `grade_level`, `room`, `status` if supplied |
| All digits (`clean_query.isdigit()`) | `CAST(s.student_id AS TEXT) LIKE ? ESCAPE '\'` with `%<escaped>` | Student ID **suffix** matching; `national_id` strictly excluded |
| Non-digit, single token `len < 3` | `s.full_name LIKE ? ESCAPE '\'` with `%<escaped>%` | Fallback because trigram requires >= 3 chars |
| Non-digit, single token `len >= 3` | `INNER JOIN (SELECT rowid, rank FROM students_fts WHERE students_fts MATCH ?) fts ON fts.rowid = s.student_id` | Quoted phrase `f'"{clean_fts}"'`, `ORDER BY fts.rank ASC, s.student_id ASC` |
| Non-digit, multi-token (`" " in clean_query`) | Splits on whitespace into non-empty `tokens`: AND-joins escaped quoted FTS5 trigram phrases (`tok.replace('"', '""')`) for `len >= 3` tokens plus `s.full_name LIKE ? ESCAPE '\'` for `< 3`-char tokens (or AND-ed `LIKE` if all tokens `< 3` chars) | Matches legacy double-space `full_name` rows against single-space queries without rebuilding the DB |

- When filtering by `grade_level` or `room`, joins the latest enrollment per student using `ROW_NUMBER() OVER (PARTITION BY student_id ORDER BY academic_year DESC, semester DESC, id DESC) = 1`; otherwise uses a correlated `LIMIT 1` subquery.
- `count_students` uses `COUNT(DISTINCT s.student_id)` when enrollment filters are active, else `COUNT(*)`, driving UI `PaginationBar` pages (`limit=50`).

---

## Related Pages
- [[wiki/database/schema|SQLite Schema & Migrations]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/apps/common-qml|Common QML Components]]

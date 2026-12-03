-- Migration 0011: Filter v_class_statistics to active students only
DROP VIEW IF EXISTS v_class_statistics;

CREATE VIEW IF NOT EXISTS v_class_statistics AS
SELECT
    e.academic_year,
    e.semester,
    e.grade_level,
    e.room,
    e.track,
    SUM(CASE WHEN s.gender = 'M' THEN 1 ELSE 0 END) AS male_count,
    SUM(CASE WHEN s.gender = 'F' THEN 1 ELSE 0 END) AS female_count,
    COUNT(*) AS total
FROM enrollments e
JOIN students s ON s.student_id = e.student_id
WHERE s.status = 'active'
GROUP BY e.academic_year, e.semester, e.grade_level, e.room, e.track;

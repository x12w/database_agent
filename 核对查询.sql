-- 1. 各大区二、三季度达标率，按变化百分点排序
WITH q AS (
 SELECT r.name AS region_name, QUARTER(s.session_date) AS quarter_no,
        COUNT(*) AS assigned, SUM(o.final_passed) AS passed
 FROM training_session s JOIN branch b ON b.id=s.branch_id JOIN region r ON r.id=b.region_id
 JOIN enrollment e ON e.session_id=s.id JOIN training_outcome o ON o.enrollment_id=e.id
 WHERE s.session_date >= '2026-04-01' AND s.session_date < '2026-10-01'
 GROUP BY r.name,QUARTER(s.session_date)
)
SELECT a.region_name AS 大区, a.assigned AS 二季应训, b.assigned AS 三季应训,
 ROUND(100*a.passed/a.assigned,2) AS 二季达标率, ROUND(100*b.passed/b.assigned,2) AS 三季达标率,
 ROUND(100*(b.passed/b.assigned-a.passed/a.assigned),2) AS 变化百分点
FROM q a JOIN q b ON a.region_name=b.region_name
WHERE a.quarter_no=2 AND b.quarter_no=3 ORDER BY 变化百分点;

-- 2. 华东按季度拆解
SELECT QUARTER(s.session_date) AS 季度, COUNT(*) AS 应训, SUM(o.attended) AS 到场,
 SUM(o.final_passed) AS 达标, SUM(1-o.attended) AS 缺席, SUM(o.attended-o.final_passed) AS 实考未过,
 ROUND(100*AVG(o.attended),2) AS 到场率, ROUND(100*SUM(o.final_passed)/SUM(o.attended),2) AS 实考通过率,
 SUM(o.final_passed-o.first_passed) AS 补考挽回
FROM training_session s JOIN branch b ON b.id=s.branch_id JOIN region r ON r.id=b.region_id
JOIN enrollment e ON e.session_id=s.id JOIN training_outcome o ON o.enrollment_id=e.id
WHERE r.name='华东' AND s.session_date >= '2026-04-01' AND s.session_date < '2026-10-01'
GROUP BY QUARTER(s.session_date) ORDER BY 季度;

-- 3. 班次与缺席原因
SELECT QUARTER(s.session_date) AS 季度, p.shift_name AS 班次, COUNT(*) AS 应训,
 SUM(a.status='缺席') AS 缺席, ROUND(100*AVG(a.status='缺席'),2) AS 缺席率,
 SUM(IF(a.absence_reason='排班冲突',1,0)) AS 排班冲突
FROM training_session s JOIN branch b ON b.id=s.branch_id JOIN region r ON r.id=b.region_id
JOIN enrollment e ON e.session_id=s.id JOIN employee p ON p.id=e.employee_id
JOIN attendance a ON a.enrollment_id=e.id
WHERE r.name='华东' AND s.session_date >= '2026-04-01' AND s.session_date < '2026-10-01'
GROUP BY QUARTER(s.session_date),p.shift_name ORDER BY 季度,班次;

-- 4. 从考试原始记录复算华东三季度
WITH attempts AS (
 SELECT enrollment_id, MAX(passed) AS final_passed, MAX(IF(attempt_no=1,passed,0)) AS first_passed
 FROM exam_attempt GROUP BY enrollment_id
)
SELECT COUNT(*) AS 应训,COUNT(t.enrollment_id) AS 实考,SUM(t.first_passed) AS 首考通过,
 SUM(t.final_passed) AS 最终通过,ROUND(100*SUM(t.final_passed)/COUNT(*),2) AS 最终达标率
FROM training_session s JOIN branch b ON b.id=s.branch_id JOIN region r ON r.id=b.region_id
JOIN enrollment e ON e.session_id=s.id LEFT JOIN attempts t ON t.enrollment_id=e.id
WHERE r.name='华东' AND s.session_date >= '2026-07-01' AND s.session_date < '2026-10-01';

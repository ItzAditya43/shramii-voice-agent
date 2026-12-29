-- Tomorrow's schedule, grouped by technician. The CLI binds d = tomorrow's date.
-- In psql, replace the bind parameter with a literal, e.g. WHERE s.schedule_date = CURRENT_DATE + 1
SELECT t.name                            AS technician,
       s.slot_id                         AS slot,
       sl.start_time                     AS starts,
       sl.end_time                       AS ends,
       COALESCE(s.visit_id, s.waitlist_id) AS job,
       c.name                            AS customer,
       COALESCE(v.appliance, w.appliance) AS appliance,
       s.status,
       s.needs_human,
       s.reason
FROM schedule s
JOIN technicians t   ON t.id = s.technician_id
JOIN slots sl        ON sl.id = s.slot_id
LEFT JOIN visits v   ON v.id = s.visit_id
LEFT JOIN waiting_list w ON w.id = s.waitlist_id
JOIN customers c     ON c.id = COALESCE(v.customer_id, w.customer_id)
WHERE s.schedule_date = :d
ORDER BY t.name, sl.start_time;

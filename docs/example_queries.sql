-- Read-only examples. Run against instance/opsguard.sqlite3.

-- Events by severity over the past day.
SELECT severity, COUNT(*) AS events
FROM logs
WHERE created_at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-24 hours')
GROUP BY severity
ORDER BY events DESC;

-- Latest metrics from every registered host (include hosts without samples).
SELECT h.hostname, m.cpu, m.memory, m.disk, m.recorded_at
FROM hosts h LEFT JOIN latest_host_metrics m ON h.id = m.host_id
ORDER BY h.hostname;

-- Top hosts by error and critical event count.
SELECT h.hostname, COUNT(l.id) AS errors
FROM hosts h
LEFT JOIN logs l ON h.id = l.host_id
    AND l.severity IN ('ERROR', 'CRITICAL')
    AND l.created_at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-24 hours')
GROUP BY h.id, h.hostname
ORDER BY errors DESC;

-- Active incident list.
SELECT a.id, h.hostname, r.name AS rule_name, a.status, a.log_count, a.created_at
FROM alerts a
JOIN hosts h ON h.id = a.host_id
JOIN alert_rules r ON r.id = a.rule_id
WHERE a.status <> 'resolved'
ORDER BY a.created_at DESC;

-- History of incident lifecycle changes.
SELECT hist.alert_id, r.name, hist.old_status, hist.new_status, hist.changed_at
FROM alert_history hist
JOIN alerts a ON a.id = hist.alert_id
JOIN alert_rules r ON r.id = a.rule_id
ORDER BY hist.alert_id, hist.id;

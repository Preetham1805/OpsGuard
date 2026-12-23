PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS hosts (
    id INTEGER PRIMARY KEY,
    hostname TEXT NOT NULL UNIQUE COLLATE NOCASE,
    ip_address TEXT NOT NULL DEFAULT '',
    environment TEXT NOT NULL CHECK (environment IN ('production', 'staging', 'development')),
    created_at TEXT NOT NULL,
    last_seen TEXT
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY,
    host_id INTEGER NOT NULL REFERENCES hosts(id) ON DELETE RESTRICT,
    severity TEXT NOT NULL CHECK (severity IN ('DEBUG','INFO','WARNING','ERROR','CRITICAL')),
    source TEXT NOT NULL,
    message TEXT NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metric_samples (
    id INTEGER PRIMARY KEY,
    host_id INTEGER NOT NULL REFERENCES hosts(id) ON DELETE RESTRICT,
    cpu REAL NOT NULL CHECK (cpu BETWEEN 0 AND 100),
    memory REAL NOT NULL CHECK (memory BETWEEN 0 AND 100),
    disk REAL NOT NULL CHECK (disk BETWEEN 0 AND 100),
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alert_rules (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    severity TEXT NOT NULL CHECK (severity IN ('DEBUG','INFO','WARNING','ERROR','CRITICAL')),
    pattern TEXT NOT NULL DEFAULT '',
    threshold INTEGER NOT NULL CHECK (threshold BETWEEN 1 AND 1000),
    window_minutes INTEGER NOT NULL CHECK (window_minutes BETWEEN 1 AND 1440),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    rule_id INTEGER NOT NULL REFERENCES alert_rules(id) ON DELETE RESTRICT,
    host_id INTEGER NOT NULL REFERENCES hosts(id) ON DELETE RESTRICT,
    trigger_log_id INTEGER NOT NULL REFERENCES logs(id) ON DELETE RESTRICT,
    log_count INTEGER NOT NULL CHECK (log_count > 0),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','acknowledged','resolved')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alert_history (
    id INTEGER PRIMARY KEY,
    alert_id INTEGER NOT NULL REFERENCES alerts(id) ON DELETE RESTRICT,
    old_status TEXT CHECK (old_status IS NULL OR old_status IN ('open','acknowledged','resolved')),
    new_status TEXT NOT NULL CHECK (new_status IN ('open','acknowledged','resolved')),
    changed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_logs_time ON logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_logs_host_severity_time ON logs(host_id, severity, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_metrics_host_time ON metric_samples(host_id, recorded_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_status_time ON alerts(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_history_alert ON alert_history(alert_id, id);
-- Prevent duplicate unresolved incidents for one host and rule.
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_alert ON alerts(rule_id, host_id)
    WHERE status IN ('open','acknowledged');

CREATE TRIGGER IF NOT EXISTS alert_created_history AFTER INSERT ON alerts
BEGIN
    INSERT INTO alert_history(alert_id, old_status, new_status, changed_at)
    VALUES (NEW.id, NULL, NEW.status, NEW.created_at);
END;

CREATE TRIGGER IF NOT EXISTS alert_status_history AFTER UPDATE OF status ON alerts
WHEN OLD.status <> NEW.status
BEGIN
    INSERT INTO alert_history(alert_id, old_status, new_status, changed_at)
    VALUES (NEW.id, OLD.status, NEW.status, NEW.updated_at);
END;

CREATE VIEW IF NOT EXISTS latest_host_metrics AS
SELECT m.* FROM metric_samples m
WHERE m.id = (
    SELECT m2.id FROM metric_samples m2
    WHERE m2.host_id = m.host_id
    ORDER BY m2.recorded_at DESC, m2.id DESC LIMIT 1
);

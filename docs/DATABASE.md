# Relational database design

SQLite initializes itself from `opsguard/schema.sql`. Foreign keys are enabled on every connection.

## Entity relationship model

```mermaid
erDiagram
    HOSTS ||--o{ LOGS : emits
    HOSTS ||--o{ METRIC_SAMPLES : reports
    HOSTS ||--o{ ALERTS : affected_by
    ALERT_RULES ||--o{ ALERTS : generates
    LOGS ||--o{ ALERTS : triggers_or_updates
    ALERTS ||--|{ ALERT_HISTORY : records
```

## Relations

- HOSTS(id PK, hostname UNIQUE, ip_address, environment, created_at, last_seen)
- LOGS(id PK, host_id FK → HOSTS, severity, source, message, created_at)
- METRIC_SAMPLES(id PK, host_id FK → HOSTS, cpu, memory, disk, recorded_at)
- ALERT_RULES(id PK, name UNIQUE, severity, pattern, threshold, window_minutes, enabled, created_at)
- ALERTS(id PK, rule_id FK → ALERT_RULES, host_id FK → HOSTS, trigger_log_id FK → LOGS, log_count, status, created_at, updated_at)
- ALERT_HISTORY(id PK, alert_id FK → ALERTS, old_status, new_status, changed_at)

Host names and rule names are case-insensitively unique. Log and metric rows reference existing hosts. Constraint checks reject unsupported statuses, severities and metric percentages. Independent entities are separated to avoid repeating host and rule descriptions in log or incident rows.

ALERTS deliberately stores a host_id alongside trigger_log_id for straightforward deduplication and alert queries. The rule engine ensures the trigger log belongs to the same host in the ingestion transaction. The schema does not enforce that cross-column relationship for direct SQL writes. Use the API for writes.

## Query and transaction design

- `idx_logs_time`: filtering and ordering logs by event time.
- `idx_logs_host_severity_time`: alert counts for one host and severity in a time window.
- `idx_metrics_host_time`: lookup of latest sample per host.
- `idx_alerts_status_time`: active incident listing.
- `idx_history_alert`: historical transitions for each incident.
- `uq_active_alert`: SQLite partial unique index prevents duplicate open or acknowledged incidents with the same host and rule.
- `latest_host_metrics`: SQL view returns the newest sample for each host, using ID to resolve timestamp ties.
- `alert_created_history` and `alert_status_history`: SQL triggers maintain a history row on creation and on status changes.

Log insertion, recording last-seen activity, counting matching recent logs, and inserting or updating qualifying incidents occur in a single transaction. SQLite's immediate transaction locks competing writes until commit, preventing simultaneous ingestions from racing to create duplicate active incidents.

## Example SQL

See `example_queries.sql` for read-only queries for dashboards and troubleshooting. Open the database with SQLite tools or run:

```bash
python -c "import sqlite3; db=sqlite3.connect('instance/opsguard.sqlite3'); print(db.execute('SELECT hostname, last_seen FROM hosts').fetchall()); db.close()"
```

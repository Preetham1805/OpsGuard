import ipaddress
import random
from datetime import timedelta

from .db import cutoff, now, stamp

SEVERITIES = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
ENVIRONMENTS = ("production", "staging", "development")


class ValidationError(Exception):
    pass


def required_text(payload, key, max_len=100):
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
        raise ValidationError(f"{key} must contain 1 to {max_len} characters.")
    return value.strip()


def optional_text(payload, key, max_len=100):
    value = payload.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > max_len:
        raise ValidationError(f"{key} must be text up to {max_len} characters.")
    return value.strip()


def choice(payload, key, values):
    value = payload.get(key)
    if value not in values:
        raise ValidationError(f"{key} must be one of: {', '.join(values)}.")
    return value


def integer(payload, key, minimum, maximum):
    value = payload.get(key)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValidationError(f"{key} must be an integer between {minimum} and {maximum}.")
    return value


def percentage(payload, key):
    value = payload.get(key)
    if type(value) not in (int, float) or not 0 <= value <= 100:
        raise ValidationError(f"{key} must be a number between 0 and 100.")
    return value


def create_host(db, payload):
    hostname = required_text(payload, "hostname", 80)
    address = optional_text(payload, "ip_address", 45)
    if address:
        try:
            ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValidationError("Enter a valid IPv4 or IPv6 address.") from exc
    environment = choice(payload, "environment", ENVIRONMENTS)
    cursor = db.execute(
        "INSERT INTO hosts(hostname, ip_address, environment, created_at) VALUES (?, ?, ?, ?)",
        (hostname, address, environment, stamp()),
    )
    return cursor.lastrowid


def host_id_from_payload(db, payload):
    host_id = integer(payload, "host_id", 1, 2**63 - 1)
    if not db.execute("SELECT 1 FROM hosts WHERE id=?", (host_id,)).fetchone():
        raise ValidationError("Host does not exist.")
    return host_id


def create_rule(db, payload):
    name = required_text(payload, "name", 80)
    severity = choice(payload, "severity", SEVERITIES)
    pattern = optional_text(payload, "pattern", 200)
    threshold = integer(payload, "threshold", 1, 1000)
    window = integer(payload, "window_minutes", 1, 1440)
    cursor = db.execute(
        """INSERT INTO alert_rules(name,severity,pattern,threshold,window_minutes,created_at)
           VALUES (?,?,?,?,?,?)""",
        (name, severity, pattern, threshold, window, stamp()),
    )
    return cursor.lastrowid


def evaluate_rules(db, host_id, log_id, severity, message, created_at):
    """Evaluate enabled rules against the newly ingested log within a single write transaction."""
    matches = db.execute(
        "SELECT * FROM alert_rules WHERE enabled=1 AND severity=?",
        (severity,),
    ).fetchall()
    result = []
    for rule in matches:
        if rule["pattern"].lower() not in message.lower():
            continue
        count = db.execute(
            """SELECT COUNT(*) FROM logs
               WHERE host_id=? AND severity=? AND created_at>=? AND created_at<=?
                 AND instr(lower(message), lower(?)) > 0""",
            (host_id, severity, cutoff(rule["window_minutes"]), created_at, rule["pattern"]),
        ).fetchone()[0]
        if count < rule["threshold"]:
            continue
        active = db.execute(
            "SELECT id FROM alerts WHERE rule_id=? AND host_id=? AND status!='resolved'",
            (rule["id"], host_id),
        ).fetchone()
        if active:
            db.execute(
                "UPDATE alerts SET log_count=?, trigger_log_id=?, updated_at=? WHERE id=?",
                (count, log_id, created_at, active["id"]),
            )
        else:
            cursor = db.execute(
                """INSERT INTO alerts(rule_id,host_id,trigger_log_id,log_count,created_at,updated_at)
                   VALUES(?,?,?,?,?,?)""",
                (rule["id"], host_id, log_id, count, created_at, created_at),
            )
            result.append(cursor.lastrowid)
    return result


def ingest_log(db, payload):
    host_id = host_id_from_payload(db, payload)
    severity = choice(payload, "severity", SEVERITIES)
    source = required_text(payload, "source", 80)
    message = required_text(payload, "message", 2000)
    timestamp = stamp()
    cursor = db.execute(
        "INSERT INTO logs(host_id,severity,source,message,created_at) VALUES(?,?,?,?,?)",
        (host_id, severity, source, message, timestamp),
    )
    db.execute("UPDATE hosts SET last_seen=? WHERE id=?", (timestamp, host_id))
    alert_ids = evaluate_rules(db, host_id, cursor.lastrowid, severity, message, timestamp)
    return {"id": cursor.lastrowid, "alert_ids": alert_ids}


def ingest_metric(db, payload):
    host_id = host_id_from_payload(db, payload)
    cpu, memory, disk = [percentage(payload, key) for key in ("cpu", "memory", "disk")]
    timestamp = stamp()
    cursor = db.execute(
        "INSERT INTO metric_samples(host_id,cpu,memory,disk,recorded_at) VALUES(?,?,?,?,?)",
        (host_id, cpu, memory, disk, timestamp),
    )
    db.execute("UPDATE hosts SET last_seen=? WHERE id=?", (timestamp, host_id))
    return cursor.lastrowid


def update_alert(db, alert_id, status):
    if status not in ("acknowledged", "resolved"):
        raise ValidationError("Status must be acknowledged or resolved.")
    row = db.execute("SELECT status FROM alerts WHERE id=?", (alert_id,)).fetchone()
    if row is None:
        return False
    if row["status"] == "resolved" and status != "resolved":
        raise ValidationError("Resolved incidents cannot be reopened.")
    if row["status"] != status:
        db.execute("UPDATE alerts SET status=?, updated_at=? WHERE id=?", (status, stamp(), alert_id))
    return True


def seed_demo(db):
    """Generate fictional events, using reserved documentation IPs, without overwriting data."""
    if db.execute("SELECT 1 FROM hosts LIMIT 1").fetchone():
        return False
    rng = random.Random(461)
    base = now()
    host_specs = [
        ("api-gateway-01", "192.0.2.10", "production"),
        ("database-01", "192.0.2.21", "production"),
        ("worker-02", "192.0.2.32", "production"),
        ("web-staging-01", "198.51.100.44", "staging"),
    ]
    host_ids = [create_host(db, dict(hostname=n, ip_address=ip, environment=e)) for n, ip, e in host_specs]
    for rule in (
        dict(name="Repeated application errors", severity="ERROR", pattern="", threshold=3, window_minutes=15),
        dict(name="Critical service failure", severity="CRITICAL", pattern="", threshold=1, window_minutes=10),
        dict(name="Repeated authentication failures", severity="WARNING", pattern="authentication failed", threshold=3, window_minutes=10),
    ):
        existing = db.execute("SELECT 1 FROM alert_rules WHERE name=?", (rule["name"],)).fetchone()
        if not existing:
            create_rule(db, rule)
    samples = [
        ("INFO", "http", "GET /health completed with status 200"),
        ("INFO", "scheduler", "Scheduled task completed"),
        ("INFO", "system", "Heartbeat received"),
        ("DEBUG", "worker", "Queue poll completed"),
        ("WARNING", "http", "Upstream response time exceeded 800 ms"),
        ("ERROR", "database", "Connection pool timeout"),
        ("INFO", "deployment", "Service configuration loaded"),
    ]
    for minutes in range(24 * 60 - 5, 15, -5):
        for host_id in host_ids:
            if rng.random() < 0.47:
                severity, source, message = rng.choices(samples, weights=[35, 25, 26, 8, 8, 4, 10])[0]
                timestamp = stamp(base - timedelta(minutes=minutes, seconds=rng.randint(0, 45)))
                db.execute(
                    "INSERT INTO logs(host_id,severity,source,message,created_at) VALUES(?,?,?,?,?)",
                    (host_id, severity, source, message, timestamp),
                )
    for host_id, cpu, mem, disk in zip(host_ids, [34, 86, 47, 24], [52, 74, 58, 36], [42, 68, 35, 29]):
        for minutes in range(120, 0, -10):
            timestamp = stamp(base - timedelta(minutes=minutes))
            db.execute(
                "INSERT INTO metric_samples(host_id,cpu,memory,disk,recorded_at) VALUES(?,?,?,?,?)",
                (host_id, max(0, min(100, cpu+rng.randint(-11, 8))), max(0,min(100,mem+rng.randint(-6,6))), disk, timestamp),
            )
        ingest_metric(db, dict(host_id=host_id, cpu=cpu, memory=mem, disk=disk))
    for _ in range(3):
        ingest_log(db, dict(host_id=host_ids[1], severity="ERROR", source="database", message="Database connection pool exhausted"))
    ingest_log(db, dict(host_id=host_ids[2], severity="CRITICAL", source="worker", message="Job processor stopped unexpectedly"))
    ingest_log(db, dict(host_id=host_ids[0], severity="INFO", source="http", message="GET /health completed with status 200"))
    ingest_log(db, dict(host_id=host_ids[3], severity="WARNING", source="http", message="Upstream response time exceeded 800 ms"))
    return True

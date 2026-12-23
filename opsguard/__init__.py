import os
import sqlite3
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, render_template, request
import click

from .db import cutoff, get_db, init_db, close_db, now, rows, stamp
from .services import (
    SEVERITIES, ValidationError, create_host, create_rule,
    ingest_log, ingest_metric, seed_demo, update_alert,
)


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=os.environ.get("OPSGUARD_DB", str(Path(app.instance_path) / "opsguard.sqlite3")),
        MAX_CONTENT_LENGTH=32 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

    def payload():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValidationError("Send a JSON object.")
        return data

    def not_found():
        return jsonify(error="Record not found."), 404

    @app.errorhandler(ValidationError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(sqlite3.IntegrityError)
    def integrity(_error):
        return jsonify(error="Record conflicts with an existing entry or database constraint."), 409

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(error="Request exceeds the 32 KB limit."), 413

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/dashboard")
    def dashboard():
        db = get_db()
        start = cutoff(24 * 60)
        recent = cutoff(15)
        totals = dict(db.execute(
            """SELECT COUNT(*) AS total_hosts,
                      COALESCE(SUM(CASE WHEN last_seen>=? THEN 1 ELSE 0 END),0) AS online_hosts
               FROM hosts""", (recent,)
        ).fetchone())
        totals.update(dict(db.execute(
            """SELECT COUNT(*) AS logs_24h,
                      COALESCE(SUM(CASE WHEN severity IN ('ERROR','CRITICAL') THEN 1 ELSE 0 END),0) AS errors_24h
               FROM logs WHERE created_at>=?""", (start,)
        ).fetchone()))
        totals["active_alerts"] = db.execute("SELECT COUNT(*) FROM alerts WHERE status!='resolved'").fetchone()[0]
        totals["error_rate"] = round(100 * totals["errors_24h"] / totals["logs_24h"], 1) if totals["logs_24h"] else 0
        buckets = {}
        current = now().replace(minute=0, second=0, microsecond=0)
        for offset in range(23, -1, -1):
            key = stamp(current - timedelta(hours=offset))[:13]
            buckets[key] = {"hour": key + ":00:00Z", "total": 0, "errors": 0}
        for row in db.execute(
            """SELECT substr(created_at,1,13) AS hour, COUNT(*) AS total,
                      SUM(CASE WHEN severity IN ('ERROR','CRITICAL') THEN 1 ELSE 0 END) AS errors
               FROM logs WHERE created_at>=? GROUP BY hour""", (start,)
        ):
            if row["hour"] in buckets:
                buckets[row["hour"]].update(total=row["total"], errors=row["errors"])
        severity = {item: 0 for item in SEVERITIES}
        for row in db.execute("SELECT severity, COUNT(*) AS count FROM logs WHERE created_at>=? GROUP BY severity", (start,)):
            severity[row["severity"]] = row["count"]
        return jsonify(totals=totals, series=list(buckets.values()), severities=severity, generated_at=stamp())

    @app.get("/api/hosts")
    def hosts():
        db = get_db()
        return jsonify(items=rows(db.execute(
            """SELECT h.*, CASE WHEN h.last_seen>=? THEN 'online' ELSE 'offline' END AS status,
                      m.cpu,m.memory,m.disk,m.recorded_at
               FROM hosts h LEFT JOIN latest_host_metrics m ON m.host_id=h.id
               ORDER BY h.hostname""", (cutoff(15),)
        )))

    @app.post("/api/hosts")
    def add_host():
        db = get_db()
        with db:
            host_id = create_host(db, payload())
        return jsonify(id=host_id), 201

    @app.get("/api/logs")
    def logs():
        db = get_db()
        clauses, params = [], []
        severity = request.args.get("severity", "")
        if severity:
            if severity not in SEVERITIES:
                raise ValidationError("Unknown severity.")
            clauses.append("l.severity=?")
            params.append(severity)
        host = request.args.get("host_id", "")
        if host:
            try:
                host_id = int(host)
                if not 1 <= host_id <= 2**63-1:
                    raise ValueError
            except ValueError:
                raise ValidationError("Invalid host ID.")
            clauses.append("l.host_id=?")
            params.append(host_id)
        search = request.args.get("q", "").strip()[:200]
        if search:
            clauses.append("(instr(lower(l.message),lower(?))>0 OR instr(lower(l.source),lower(?))>0)")
            params.extend([search, search])
        try:
            limit = int(request.args.get("limit", 100))
            offset = int(request.args.get("offset", 0))
            if not 1 <= limit <= 500 or not 0 <= offset <= 1_000_000:
                raise ValueError
        except ValueError:
            raise ValidationError("Invalid limit or offset.")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        total = db.execute("SELECT COUNT(*) FROM logs l" + where, params).fetchone()[0]
        items = rows(db.execute(
            """SELECT l.*,h.hostname FROM logs l JOIN hosts h ON h.id=l.host_id""" + where +
            " ORDER BY l.created_at DESC,l.id DESC LIMIT ? OFFSET ?", [*params, limit, offset]
        ))
        return jsonify(items=items, total=total, limit=limit, offset=offset)

    @app.post("/api/logs")
    def add_log():
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            result = ingest_log(db, payload())
        return jsonify(result), 201

    @app.post("/api/metrics")
    def add_metric():
        db = get_db()
        with db:
            metric_id = ingest_metric(db, payload())
        return jsonify(id=metric_id), 201

    @app.get("/api/rules")
    def rules():
        return jsonify(items=rows(get_db().execute("SELECT * FROM alert_rules ORDER BY id DESC")))

    @app.post("/api/rules")
    def add_rule():
        db = get_db()
        with db:
            rule_id = create_rule(db, payload())
        return jsonify(id=rule_id), 201

    @app.patch("/api/rules/<int:rule_id>")
    def toggle_rule(rule_id):
        enabled = payload().get("enabled")
        if type(enabled) is not bool:
            raise ValidationError("enabled must be true or false.")
        db = get_db()
        with db:
            cursor = db.execute("UPDATE alert_rules SET enabled=? WHERE id=?", (int(enabled), rule_id))
        return jsonify(id=rule_id, enabled=enabled) if cursor.rowcount else not_found()

    @app.get("/api/alerts")
    def alerts():
        return jsonify(items=rows(get_db().execute(
            """SELECT a.*, h.hostname, r.name AS rule_name, r.severity,
                      l.message AS trigger_message
               FROM alerts a JOIN hosts h ON h.id=a.host_id
               JOIN alert_rules r ON r.id=a.rule_id JOIN logs l ON l.id=a.trigger_log_id
               ORDER BY CASE a.status WHEN 'open' THEN 0 WHEN 'acknowledged' THEN 1 ELSE 2 END,
               a.created_at DESC, a.id DESC LIMIT 250"""
        )))

    @app.patch("/api/alerts/<int:alert_id>")
    def change_alert(alert_id):
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            found = update_alert(db, alert_id, payload().get("status"))
        return jsonify(id=alert_id) if found else not_found()

    @app.get("/api/alerts/<int:alert_id>/history")
    def history(alert_id):
        db = get_db()
        if not db.execute("SELECT 1 FROM alerts WHERE id=?", (alert_id,)).fetchone():
            return not_found()
        return jsonify(items=rows(db.execute(
            "SELECT * FROM alert_history WHERE alert_id=? ORDER BY id", (alert_id,)
        )))

    @app.post("/api/demo/seed")
    def seed():
        payload()
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            seeded = seed_demo(db)
        return jsonify(seeded=seeded, message="Sample data loaded." if seeded else "Existing hosts found. Sample data was not loaded.")

    @app.cli.command("seed-demo")
    def seed_cli():
        """Insert fictional hosts and events into an empty database."""
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            seeded = seed_demo(db)
        click.echo("Sample data loaded." if seeded else "Existing hosts found. No changes made.")

    return app

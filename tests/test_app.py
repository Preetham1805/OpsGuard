import sqlite3
import tempfile
import unittest
from pathlib import Path

from opsguard import create_app
from opsguard.db import get_db


class OpsGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(self.temp.name) / "test.db")})
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def host(self, name="test-host"):
        resp = self.client.post("/api/hosts", json={
            "hostname": name, "environment": "development", "ip_address": "192.0.2.8",
        })
        self.assertEqual(resp.status_code, 201)
        return resp.json["id"]

    def rule(self, threshold=2, pattern="timeout", name="Error rule"):
        r = self.client.post("/api/rules", json={
            "name": name, "severity": "ERROR", "pattern": pattern, "threshold": threshold, "window_minutes": 15,
        })
        self.assertEqual(r.status_code, 201)
        return r.json["id"]

    def log(self, host, severity="ERROR", message="Connection Timeout"):
        r = self.client.post("/api/logs", json={
            "host_id": host, "severity": severity, "source": "test", "message": message,
        })
        self.assertEqual(r.status_code, 201)
        return r.json

    def test_home_and_empty_database(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/dashboard").json["totals"]["total_hosts"], 0)

    def test_host_validation_unique_constraint(self):
        self.host()
        self.assertEqual(self.client.post("/api/hosts", json={
            "hostname": "TEST-HOST", "environment": "development"
        }).status_code, 409)
        self.assertEqual(self.client.post("/api/hosts", json={
            "hostname": "bad", "environment": "invalid"
        }).status_code, 400)
        self.assertEqual(self.client.post("/api/hosts", json={
            "hostname": "bad", "environment": "production", "ip_address": "999.1.2.3"
        }).status_code, 400)

    def test_rule_threshold_exact_severity_pattern_and_per_host(self):
        h1, h2 = self.host(), self.host("other")
        self.rule()
        self.assertEqual(self.log(h1, "INFO")["alert_ids"], [])
        self.assertEqual(self.log(h1, message="Different error")["alert_ids"], [])
        self.assertEqual(self.log(h1)["alert_ids"], [])
        self.assertEqual(self.log(h2)["alert_ids"], [])
        r = self.log(h1)
        self.assertEqual(len(r["alert_ids"]), 1)
        self.assertEqual(self.log(h1)["alert_ids"], [])
        alerts = self.client.get("/api/alerts").json["items"]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["log_count"], 3)
        self.assertEqual(alerts[0]["host_id"], h1)

    def test_rule_window_excludes_old_events(self):
        h = self.host()
        self.rule()
        r = self.log(h)
        with self.app.app_context():
            db = get_db()
            with db:
                db.execute("UPDATE logs SET created_at='2000-01-01T00:00:00Z' WHERE id=?", (r["id"],))
        self.assertEqual(self.log(h)["alert_ids"], [])
        self.assertEqual(len(self.log(h)["alert_ids"]), 1)

    def test_rule_disable_enable(self):
        h = self.host()
        rule = self.rule(threshold=1, pattern="")
        self.assertEqual(self.client.patch(f"/api/rules/{rule}", json={"enabled": False}).status_code, 200)
        self.assertEqual(self.log(h)["alert_ids"], [])
        self.assertEqual(self.client.patch(f"/api/rules/{rule}", json={"enabled": True}).status_code, 200)
        self.assertEqual(len(self.log(h)["alert_ids"]), 1)

    def test_incident_lifecycle_history_and_recurrence(self):
        h = self.host()
        self.rule(threshold=1, pattern="")
        first = self.log(h)["alert_ids"][0]
        self.assertEqual(self.client.patch(f"/api/alerts/{first}", json={"status":"acknowledged"}).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/alerts/{first}", json={"status":"resolved"}).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/alerts/{first}", json={"status":"acknowledged"}).status_code, 400)
        history = self.client.get(f"/api/alerts/{first}/history").json["items"]
        self.assertEqual([h["new_status"] for h in history], ["open", "acknowledged", "resolved"])
        second = self.log(h)["alert_ids"][0]
        self.assertNotEqual(first, second)
        self.assertEqual(self.client.get("/api/dashboard").json["totals"]["active_alerts"], 1)

    def test_search_filters_and_pagination(self):
        h1, h2 = self.host(), self.host("other")
        self.log(h1, "ERROR", "Connection timeout")
        self.log(h1, "INFO", "Recovered")
        self.log(h2, "WARNING", "Connection timeout")
        r = self.client.get(f"/api/logs?host_id={h1}&severity=ERROR&q=TIMEOUT")
        self.assertEqual(r.json["total"], 1)
        self.assertEqual(self.client.get("/api/logs?limit=1&offset=1").json["total"], 3)
        self.assertEqual(len(self.client.get("/api/logs?limit=1&offset=1").json["items"]), 1)
        self.assertEqual(self.client.get("/api/logs?q=%27%20OR%201%3D1%20--").json["total"], 0)

    def test_metrics_latest_and_validation(self):
        h = self.host()
        for cpu in (25, 72):
            r = self.client.post("/api/metrics", json={"host_id":h,"cpu":cpu,"memory":60,"disk":45})
            self.assertEqual(r.status_code, 201)
        host = self.client.get("/api/hosts").json["items"][0]
        self.assertEqual(host["cpu"], 72)
        self.assertEqual(host["status"], "online")
        self.assertEqual(self.client.post("/api/metrics", json={"host_id":h,"cpu":101,"memory":60,"disk":45}).status_code,400)
        self.assertEqual(self.client.post("/api/metrics", json={"host_id":999,"cpu":40,"memory":60,"disk":45}).status_code,400)

    def test_foreign_keys_and_demo_seed(self):
        r = self.client.post("/api/demo/seed", json={})
        self.assertTrue(r.json["seeded"])
        self.assertFalse(self.client.post("/api/demo/seed", json={}).json["seeded"])
        totals = self.client.get("/api/dashboard").json["totals"]
        self.assertEqual(totals["total_hosts"], 4)
        self.assertEqual(totals["active_alerts"], 2)
        self.assertGreater(totals["logs_24h"], 100)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            with self.assertRaises(sqlite3.IntegrityError), db:
                db.execute("INSERT INTO logs(host_id,severity,source,message,created_at) VALUES(99999,'INFO','test','test','2026-01-01T00:00:00Z')")

    def test_malformed_requests(self):
        self.assertEqual(self.client.post("/api/logs", json=[]).status_code, 400)
        self.assertEqual(self.client.post("/api/logs", json={"host_id":"1"}).status_code, 400)
        self.assertEqual(self.client.get("/api/logs?limit=0").status_code, 400)
        self.assertEqual(self.client.get("/api/alerts/999/history").status_code, 404)
        self.assertEqual(self.client.patch("/api/rules/999", json={"enabled":True}).status_code, 404)


if __name__ == "__main__":
    unittest.main()

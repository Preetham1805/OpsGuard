"""Send synthetic events to a running OpsGuard server."""
import argparse
import random
import time

from client import request

EVENTS = [
    ("INFO", "api", "Health check completed successfully"),
    ("INFO", "worker", "Background task completed"),
    ("WARNING", "http", "Request latency exceeded 800 ms"),
    ("ERROR", "database", "Database connection pool exhausted"),
    ("CRITICAL", "worker", "Job processor stopped unexpectedly"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    parser.add_argument("--host-id", type=int, help="Target registered host ID; defaults to first host")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--interval", type=float, default=1)
    args = parser.parse_args()
    if args.count < 1 or args.interval < 0:
        parser.error("Count must be positive and interval cannot be negative.")
    try:
        hosts = request(args.base_url, "/api/hosts")["items"]
        if not hosts:
            parser.error("Register a host or load demo data before generating events.")
        host_id = args.host_id if args.host_id is not None else hosts[0]["id"]
        if host_id not in {host["id"] for host in hosts}:
            parser.error("Host ID not found.")
        for index in range(args.count):
            severity, source, message = random.choices(EVENTS, weights=[40, 30, 12, 12, 6])[0]
            result = request(args.base_url, "/api/logs", {
                "host_id": host_id, "severity": severity,
                "source": source, "message": "[synthetic] " + message,
            })
            print(f"Event {result['id']} | {severity} | New incidents: {result['alert_ids']}", flush=True)
            if index + 1 < args.count:
                time.sleep(args.interval)
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()

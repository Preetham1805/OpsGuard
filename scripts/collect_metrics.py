"""Optional local collector. Reports CPU, memory and filesystem percentages only."""
import argparse
import os
import time

from client import request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    parser.add_argument("--host-id", type=int, required=True)
    parser.add_argument("--path", default=os.path.abspath(os.sep), help="Filesystem path for disk usage")
    parser.add_argument("--interval", type=float, default=15)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.host_id < 1 or args.interval < 1:
        parser.error("Host ID must be positive, and interval must be at least 1 second.")
    try:
        import psutil
    except ImportError:
        parser.exit(1, "Install the optional collector dependency: pip install -r requirements-agent.txt\n")
    try:
        while True:
            cpu = psutil.cpu_percent(interval=1)
            memory = psutil.virtual_memory().percent
            disk = psutil.disk_usage(args.path).percent
            result = request(args.base_url, "/api/metrics", {
                "host_id": args.host_id, "cpu": cpu, "memory": memory, "disk": disk,
            })
            print(f"Sample {result['id']}: CPU {cpu:.1f}% | memory {memory:.1f}% | disk {disk:.1f}%", flush=True)
            if args.once:
                break
            time.sleep(args.interval)
    except (RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()

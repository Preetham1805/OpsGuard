"""Report local resource metrics and sustained threshold events to OpsGuard."""

import argparse
import math
import os
import time

from client import request


class ThresholdTracker:
    """Emit one warning per high-usage episode and one recovery event."""

    def __init__(self, thresholds, consecutive):
        self.thresholds = thresholds
        self.consecutive = consecutive
        self.streaks = {metric: 0 for metric in thresholds}
        self.active = {metric: False for metric in thresholds}

    def observe(self, values):
        events = []

        for metric, threshold in self.thresholds.items():
            value = values[metric]

            if value >= threshold:
                self.streaks[metric] += 1

                if (
                    self.streaks[metric] >= self.consecutive
                    and not self.active[metric]
                ):
                    self.active[metric] = True

                    events.append((
                        "WARNING",
                        f"Resource threshold exceeded: {metric} "
                        f"{value:.1f}% (limit {threshold:g}%, "
                        f"{self.consecutive} consecutive samples)"
                    ))

            else:
                self.streaks[metric] = 0

                if self.active[metric]:
                    self.active[metric] = False

                    events.append((
                        "INFO",
                        f"Resource usage recovered: {metric} "
                        f"{value:.1f}% (limit {threshold:g}%)"
                    ))

        return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:5000"
    )

    parser.add_argument("--host-id", type=int, required=True)

    parser.add_argument(
        "--path",
        default=os.path.abspath(os.sep),
        help="Filesystem path for disk usage"
    )

    parser.add_argument("--interval", type=float, default=15)
    parser.add_argument("--once", action="store_true")

    parser.add_argument(
        "--cpu-threshold", type=float, default=90
    )

    parser.add_argument(
        "--memory-threshold", type=float, default=80
    )

    parser.add_argument(
        "--disk-threshold", type=float, default=90
    )

    parser.add_argument(
        "--consecutive",
        type=int,
        default=3,
        help="Number of consecutive high samples before warning"
    )

    args = parser.parse_args()

    thresholds = {
        "cpu": args.cpu_threshold,
        "memory": args.memory_threshold,
        "disk": args.disk_threshold,
    }

    if (
        args.host_id < 1
        or not math.isfinite(args.interval)
        or args.interval < 1
        or args.consecutive < 1
        or any(
            not math.isfinite(x) or not 0 < x <= 100
            for x in thresholds.values()
        )
    ):
        parser.error(
            "Use a positive host ID, interval >= 1, "
            "consecutive >= 1, and thresholds > 0 and <= 100."
        )

    try:
        import psutil
    except ImportError:
        parser.exit(
            1,
            "Install psutil: python -m pip install "
            "-r requirements-agent.txt\n"
        )

    tracker = ThresholdTracker(
        thresholds,
        args.consecutive
    )

    try:
        while True:
            values = {
                "cpu": psutil.cpu_percent(interval=1),
                "memory": psutil.virtual_memory().percent,
                "disk": psutil.disk_usage(args.path).percent,
            }

            result = request(
                args.base_url,
                "/api/metrics",
                {
                    "host_id": args.host_id,
                    **values,
                }
            )

            print(
                f"Sample {result['id']}: "
                f"CPU {values['cpu']:.1f}% | "
                f"memory {values['memory']:.1f}% | "
                f"disk {values['disk']:.1f}%",
                flush=True
            )

            for severity, message in tracker.observe(values):

                event = request(
                    args.base_url,
                    "/api/logs",
                    {
                        "host_id": args.host_id,
                        "severity": severity,
                        "source": "resource-monitor",
                        "message": message,
                    }
                )

                print(
                    f"{severity}: {message} | "
                    f"New incidents: {event['alert_ids']}",
                    flush=True
                )

            if args.once:
                break

            time.sleep(args.interval)

    except (RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")

    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
"""Print live lag for the simulator's consumer groups every few seconds.

Run: python -m scripts.watch_lag            (loop)
     python -m scripts.watch_lag --once     (single snapshot)
"""

from __future__ import annotations

import argparse
import time

from app.kafka_tools import get_consumer_lag
from simulator.topics import ANALYTICS_GROUP, INGESTION_GROUP


def print_group(group: str) -> None:
    result = get_consumer_lag(group)
    if "error" in result:
        print(f"{group:<18} ERROR {result['error']}")
        return
    parts = "  ".join(f"p{p['partition']}={p['lag']}" for p in result["partitions"])
    print(
        f"{group:<18} total_lag={result['total_lag']:<7} members={result['members']} "
        f"state={result['state']:<10} {parts}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()

    try:
        while True:
            print(time.strftime("%H:%M:%S"))
            for group in (INGESTION_GROUP, ANALYTICS_GROUP):
                print_group(group)
            if args.once:
                return
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

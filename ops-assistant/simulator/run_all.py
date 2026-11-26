"""Start the producer and both consumers together; Ctrl+C stops all three.

Run: python -m simulator.run_all
"""

from __future__ import annotations

import subprocess
import sys
import time

MODULES = ["simulator.producer", "simulator.fast_consumer", "simulator.slow_consumer"]


def main() -> None:
    # Separate processes, like separate services in the real platform.
    procs = [subprocess.Popen([sys.executable, "-m", m]) for m in MODULES]
    print("Simulator running. Watch lag with: python -m scripts.watch_lag")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(timeout=10)


if __name__ == "__main__":
    main()

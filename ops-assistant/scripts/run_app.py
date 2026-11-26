"""Start the API (port 8000) and the Streamlit UI (port 8501) together; Ctrl+C stops both.

Run: python -m scripts.run_app
"""

from __future__ import annotations

import subprocess
import sys
import time

COMMANDS = [
    [sys.executable, "-m", "uvicorn", "app.api:app", "--port", "8000"],
    [sys.executable, "-m", "streamlit", "run", "app/ui.py", "--server.headless", "true",
     "--browser.gatherUsageStats", "false"],
]


def main() -> None:
    procs = [subprocess.Popen(cmd) for cmd in COMMANDS]
    print("API: http://localhost:8000/docs   UI: http://localhost:8501")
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

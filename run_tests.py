"""Run every automated check in this project.

    python run_tests.py

Each check is a standalone script that prints its own results and exits with
a non-zero code when something is wrong. The scripts that need a camera or a
video window are not part of this list.
"""

import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

TESTS = [
    "test_database.py",
    "test_trends.py",
    "test_analytics.py",
    "test_review.py",
    "test_runtime.py",
    "test_reports.py",
    "test_mortality_sim.py",
    "test_notifications.py",
    "test_video.py",
]

# These need a real camera or a video window, so they are run by hand.
MANUAL = ["test_detection.py", "test_tracking.py"]


def main():
    python = sys.executable
    results = []

    for name in TESTS:
        print(f"\n{'=' * 60}\n{name}\n{'=' * 60}")
        completed = subprocess.run(
            [python, str(BASE / name)],
            cwd=str(BASE),
            capture_output=True,
            text=True,
        )
        print(completed.stdout.strip())
        if completed.stderr.strip():
            print(completed.stderr.strip())
        results.append((name, completed.returncode == 0))

    print(f"\n{'=' * 60}\nSUMMARY\n{'=' * 60}")
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")

    failed = [name for name, ok in results if not ok]
    print()
    if failed:
        print(f"{len(failed)} of {len(results)} checks failed: {', '.join(failed)}")
        print("Run the failing script by itself to see what went wrong.")
        return 1

    print(f"All {len(results)} checks passed.")
    print("Scripts that need a camera or a video window (run them by hand):")
    print("  " + ", ".join(MANUAL))
    return 0


if __name__ == "__main__":
    sys.exit(main())

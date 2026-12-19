"""Repeat selected end-to-end checks and write an evidence-backed success report.

Desktop suites open real windows. Run them explicitly while the desktop is free.
"""
import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

SUITES = {
    "browser": "browser_headless.py",
    "native": "native_apps.py",
    "surfaces": "app_surfaces.py",
    "visual": "visual_fallback.py",
}


def main():
    parser = argparse.ArgumentParser(description="Repeat Jarvis live checks and record observed pass rates")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--suites", nargs="+", choices=sorted(SUITES), default=["browser"])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.repeat <= 20:
        parser.error("--repeat must be between 1 and 20")
    rows = []
    for suite in args.suites:
        for iteration in range(1, args.repeat + 1):
            try:
                result = subprocess.run(
                    [sys.executable, str(Path(__file__).with_name(SUITES[suite]))],
                    cwd=Path(__file__).resolve().parents[2], capture_output=True,
                    text=True, timeout=600, check=False)
                row = {"suite": suite, "iteration": iteration, "passed": result.returncode == 0,
                       "exit_code": result.returncode,
                       "output": (result.stdout + result.stderr)[-4000:]}
            except subprocess.TimeoutExpired as exc:
                row = {"suite": suite, "iteration": iteration, "passed": False,
                       "exit_code": None, "output": f"Timed out after {exc.timeout} seconds"}
            rows.append(row)
            print(f"{suite} {iteration}/{args.repeat}: {'PASS' if row['passed'] else 'FAIL'}", flush=True)
    summary = {}
    for suite in args.suites:
        passed = sum(row["passed"] for row in rows if row["suite"] == suite)
        summary[suite] = {"passed": passed, "total": args.repeat,
                          "success_rate": round(passed / args.repeat, 3)}
    report = {"created_utc": datetime.now(UTC).isoformat(), "summary": summary, "runs": rows}
    output = args.output or Path("artifacts") / (
        f"reliability-{'-'.join(args.suites)}-{datetime.now(UTC):%Y%m%dT%H%M%S}.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Report: {output}")
    if not all(row["passed"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

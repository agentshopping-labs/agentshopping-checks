#!/usr/bin/env python3
"""Command line entry point.

Usage:
  python3 cli.py run task.json --evidence-dir evidence --report report.json
  python3 cli.py replay report.json --evidence-dir evidence
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks.engine import run_live  # noqa: E402
from checks.meta import (  # noqa: E402
    CHECKER_VERSION,
    DEFAULT_TIMEOUT_SECONDS,
    SPEC_COMMIT,
    SPEC_VERSION,
)
from checks.replay import replay as replay_evidence  # noqa: E402


def _print_summary(report: dict) -> None:
    print(f"AgentShopping Checks {CHECKER_VERSION} | AgentReady {SPEC_VERSION} @ {SPEC_COMMIT[:10]}")
    for r in report["results"]:
        print(f"  {r['requirement_id']}: {r['verdict']}")
    print(f"exit code: {report['exit_code']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replayable AgentReady MUST checks")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="capture live evidence and evaluate")
    p_run.add_argument("task", help="task scope JSON")
    p_run.add_argument("--evidence-dir", required=True)
    p_run.add_argument("--report", required=True)
    p_run.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)

    p_replay = sub.add_parser("replay", help="re-evaluate captured evidence offline")
    p_replay.add_argument("report")
    p_replay.add_argument("--evidence-dir", required=True)

    args = parser.parse_args(argv)

    if args.command == "run":
        task = json.loads(Path(args.task).read_text(encoding="utf-8"))
        report = run_live(task, args.evidence_dir, args.timeout)
        Path(args.report).write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        _print_summary(report)
        return report["exit_code"]

    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    result = replay_evidence(report, args.evidence_dir)
    print(json.dumps(result["comparison"], indent=2))
    integrity = result["evidence_integrity"]
    print(f"evidence integrity: verified={integrity['verified']} "
          f"checked={integrity['exchanges_checked']}/{integrity['exchanges_declared']}")
    for problem in integrity["problems"]:
        print(f"  ! {problem}")
    print("all identical:", result["all_identical"])
    if not result["all_identical"] or not integrity["verified"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

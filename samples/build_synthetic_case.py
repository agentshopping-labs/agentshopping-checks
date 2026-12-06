"""Build a synthetic before/after diagnostic case without network access.

This is the exact shape a paying buyer receives: scoped task, captured evidence,
JSON report, and a replay command. The "storefront" here is fabricated.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from checks.checks import (  # noqa: E402
    evaluate_act_10,
    evaluate_find_01,
    evaluate_read_01,
    evaluate_read_02,
)
from checks.engine import _build_report  # noqa: E402
from checks.models import Exchange  # noqa: E402

TASK = {
    "scope_name": "synthetic storefront — variant inventory task",
    "profile": "product",
    "base_url": "https://shop.example/",
    "agent_user_agent": "GPTBot/1.0",
    "task": {
        "url": "https://shop.example/products/blue-variant",
        "expect": {"type": "contains", "value": "In stock: 3"},
    },
    "nonexistent_url": "https://shop.example/nonexistent-path-fixture",
    "act_probes": ["/mcp"],
}


def _write_case(dir_path: Path, fixed: bool) -> dict:
    dir_path.mkdir(parents=True, exist_ok=True)
    html = (
        b"<html><body><h1>Blue variant</h1>"
        + (b"In stock: 3" if fixed else b"<div id=stock></div>")
        + b"</body></html>"
    )
    robots_body = b"User-agent: *\nAllow: /\n"
    missing_status = 404 if fixed else 200
    missing_body = b"Not found" if fixed else b"<html>generic page shell</html>"
    mcp_status = 405 if fixed else 404
    mcp_body = b'{"jsonrpc":"2.0"}' if fixed else b"not found"

    fixtures = [
        ("ex001", "https://shop.example/robots.txt", "agent", 200, robots_body),
        ("ex002", "https://shop.example/", "GPTBot/1.0", 200, b"home"),
        ("ex003", "https://shop.example/products/blue-variant", "agent", 200, html),
        ("ex004", "https://shop.example/nonexistent-path-fixture", "agent",
         missing_status, missing_body),
        ("ex005", "https://shop.example/mcp", "agent", mcp_status, mcp_body),
    ]
    exchanges = []
    for ex_id, url, ua, status, body in fixtures:
        body_file = f"{ex_id}.body"
        (dir_path / body_file).write_bytes(body)
        exchanges.append(
            Exchange(
                id=ex_id,
                method="GET",
                url=url,
                user_agent=ua,
                requested_at="2026-12-04T09:00:00Z",
                status=status,
                headers={"Content-Type": "text/html"},
                body_file=body_file,
                # Real digest, not a placeholder: `cli.py replay` compares the
                # stored bytes against this value, so a placeholder makes the
                # shipped samples fail their own integrity check (exit 2).
                body_sha256=hashlib.sha256(body).hexdigest(),
                body_length=len(body),
            )
        )

    manifest = {ex.id: ex.to_dict() for ex in exchanges}
    (dir_path / "exchanges.json").write_text(json.dumps(manifest, indent=2))
    loader = lambda ex: (dir_path / ex.body_file).read_bytes() if ex.body_file else b""
    by = {ex.url: ex for ex in exchanges}
    results = [
        evaluate_find_01(TASK, by["https://shop.example/robots.txt"],
                         by["https://shop.example/"], loader),
        evaluate_read_01(TASK, by["https://shop.example/products/blue-variant"], loader),
        evaluate_read_02(
            TASK,
            by["https://shop.example/products/blue-variant"],
            by["https://shop.example/nonexistent-path-fixture"],
            exchanges,
            loader,
        ),
        evaluate_act_10(TASK, [by["https://shop.example/mcp"]], loader),
    ]
    report = _build_report(TASK, results, str(dir_path), exchanges)
    (dir_path / "report.json").write_text(json.dumps(report, indent=2))
    return report


def main() -> int:
    before = _write_case(ROOT / "samples" / "synthetic-before-fix", fixed=False)
    after = _write_case(ROOT / "samples" / "synthetic-after-fix", fixed=True)
    print("before:", [(r["requirement_id"], r["verdict"]) for r in before["results"]],
          "exit", before["exit_code"])
    print("after: ", [(r["requirement_id"], r["verdict"]) for r in after["results"]],
          "exit", after["exit_code"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

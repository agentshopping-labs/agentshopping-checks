"""Live run engine: capture evidence, then evaluate through the pure checks."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from . import meta
from .checks import (
    evaluate_act_10,
    evaluate_find_01,
    evaluate_read_01,
    evaluate_read_02,
)
from .httpfetch import DEFAULT_UA, EvidenceStore, utc_now_iso
from .models import FAIL, INCONCLUSIVE, NOT_APPLICABLE, PASS


def _missing_url(task: dict[str, Any]) -> str:
    if task.get("nonexistent_url"):
        return task["nonexistent_url"]
    base = task["base_url"].rstrip("/")
    token = uuid.uuid4().hex[:12]
    path = task.get("nonexistent_path", "/nonexistent-path-")
    return f"{base}{path}{token}"


def run_live(task: dict[str, Any], evidence_dir: str, timeout: int) -> dict[str, Any]:
    store = EvidenceStore(evidence_dir)
    base = task["base_url"].rstrip("/")
    task = dict(task)
    task.setdefault("agent_user_agent", "GPTBot/1.0")

    robots_ex = store.fetch(f"{base}/robots.txt", user_agent=DEFAULT_UA, timeout=timeout)
    agent_ex = store.fetch(base + "/", user_agent=task["agent_user_agent"], timeout=timeout)
    task_ex = store.fetch(task["task"]["url"], user_agent=DEFAULT_UA, timeout=timeout)
    missing_url = _missing_url(task)
    task["nonexistent_url"] = missing_url
    missing_ex = store.fetch(missing_url, user_agent=DEFAULT_UA, timeout=timeout)

    act_exs = []
    if task.get("profile") == "product":
        for path in task.get("act_probes", ["/mcp", "/openapi.json"]):
            probe_url = path if path.startswith("http") else base + path
            act_exs.append(store.fetch(probe_url, user_agent=DEFAULT_UA, timeout=timeout))

    loader = store.load_decoded_body
    results = [
        evaluate_find_01(task, robots_ex, agent_ex, loader),
        evaluate_read_01(task, task_ex, loader),
        evaluate_read_02(task, task_ex, missing_ex, list(store.exchanges.values()), loader),
        evaluate_act_10(task, act_exs, loader),
    ]

    store.save_manifest()
    return _build_report(task, results, evidence_dir, list(store.exchanges.values()))


def _evidence_digests(exchanges) -> list[dict[str, Any]]:
    """Self-verifying digest of every captured exchange, embedded in the report."""
    out = []
    for ex in sorted(exchanges, key=lambda e: e.id):
        out.append(
            {
                "exchange_id": ex.id,
                "url": ex.url,
                "user_agent": ex.user_agent,
                "requested_at": ex.requested_at,
                "status": ex.status,
                "body_sha256": ex.body_sha256,
                "body_length": ex.body_length,
                "error": ex.error,
            }
        )
    return out


def _manifest_sha256(evidence_dir: str) -> str | None:
    from hashlib import sha256
    from pathlib import Path

    path = Path(evidence_dir) / "exchanges.json"
    if not path.exists():
        return None
    return sha256(path.read_bytes()).hexdigest()


def _build_report(task: dict[str, Any], results, evidence_dir: str,
                  exchanges=None) -> dict[str, Any]:
    verdicts = [r.verdict for r in results]
    if FAIL in verdicts:
        exit_code = meta.EXIT_CONFIRMED_FAILURE
    elif INCONCLUSIVE in verdicts:
        exit_code = meta.EXIT_INCOMPLETE
    else:
        exit_code = meta.EXIT_ALL_PASS  # PASS and NOT_APPLICABLE only

    return {
        "report_schema": "agentshopping-checks/report/v1",
        "generated_at": utc_now_iso(),
        "checker": {"name": meta.CHECKER_NAME, "version": meta.CHECKER_VERSION},
        "spec": {
            "name": meta.SPEC_NAME,
            "version": meta.SPEC_VERSION,
            "commit": meta.SPEC_COMMIT,
            "canonical": meta.SPEC_CANONICAL,
        },
        "task": task,
        "evidence_manifest": "exchanges.json",
        "evidence_manifest_sha256": _manifest_sha256(evidence_dir),
        "evidence": _evidence_digests(exchanges) if exchanges else [],
        "results": [r.to_dict() for r in results],
        "exit_code": exit_code,
        "verdict_summary": {
            "pass": verdicts.count(PASS),
            "fail": verdicts.count(FAIL),
            "inconclusive": verdicts.count(INCONCLUSIVE),
            "not_applicable": verdicts.count(NOT_APPLICABLE),
        },
    }

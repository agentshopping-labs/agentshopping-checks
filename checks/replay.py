"""Offline replay: re-evaluate stored evidence without any network access."""

from __future__ import annotations

from typing import Any

from .checks import (
    evaluate_act_10,
    evaluate_find_01,
    evaluate_read_01,
    evaluate_read_02,
)
from .httpfetch import EvidenceStore
from .models import CheckResult, Exchange


def replay(report: dict[str, Any], evidence_dir: str) -> dict[str, Any]:
    store = EvidenceStore.open_readonly(evidence_dir)
    task = report["task"]
    exs = store.exchanges

    def find_ex(predicate) -> Exchange | None:
        return next((ex for ex in exs.values() if predicate(ex)), None)

    robots_ex = find_ex(lambda ex: ex.url.endswith("/robots.txt"))
    agent_ex = find_ex(lambda ex: ex.user_agent == task["agent_user_agent"])
    task_ex = find_ex(lambda ex: ex.url == task["task"]["url"])
    missing_ex = find_ex(lambda ex: ex.url == task.get("nonexistent_url"))
    act_exs = [ex for ex in exs.values() if ex.url in task.get("act_probes", []) or
               (ex.url.rstrip("/").endswith("/mcp") and task.get("profile") == "product")]

    loader = store.load_decoded_body
    results: list[CheckResult] = [
        evaluate_find_01(task, robots_ex, agent_ex, loader),
        evaluate_read_01(task, task_ex, loader),
        evaluate_read_02(task, task_ex, missing_ex, list(exs.values()), loader),
        evaluate_act_10(task, act_exs, loader),
    ]

    original = {r["requirement_id"]: r["verdict"] for r in report["results"]}
    comparison = []
    for r in results:
        old = original.get(r.requirement_id)
        comparison.append(
            {
                "requirement_id": r.requirement_id,
                "original_verdict": old,
                "replay_verdict": r.verdict,
                "identical": old == r.verdict,
            }
        )

    return {
        "replay_schema": "agentshopping-checks/replay/v1",
        "checker_version": report["checker"]["version"],
        "spec": report["spec"],
        "evidence_integrity": verify_evidence(report, evidence_dir),
        "comparison": comparison,
        "all_identical": all(c["identical"] for c in comparison),
        "replayed_results": [r.to_dict() for r in results],
    }


def verify_evidence(report: dict[str, Any], evidence_dir: str) -> dict[str, Any]:
    """Check that the bytes on disk still match the hashes the report carries.

    A report only proves something if the evidence it cites is unchanged. This
    walks the report's own digests against the stored manifest and body files,
    so a client (or a reviewer) can detect a report edited after capture.
    """
    from hashlib import sha256
    from pathlib import Path

    problems: list[str] = []
    checked = 0
    declared = report.get("evidence") or []
    store = EvidenceStore.open_readonly(evidence_dir)

    manifest_path = Path(evidence_dir) / "exchanges.json"
    expected_manifest = report.get("evidence_manifest_sha256")
    if expected_manifest:
        if not manifest_path.exists():
            problems.append("evidence manifest missing on disk")
        else:
            actual = sha256(manifest_path.read_bytes()).hexdigest()
            if actual != expected_manifest:
                problems.append("evidence manifest bytes changed since the report was written")

    for item in declared:
        ex_id = item.get("exchange_id")
        ex = store.exchanges.get(ex_id)
        checked += 1
        if ex is None:
            problems.append(f"{ex_id}: exchange missing from manifest")
            continue
        if item.get("body_sha256") and ex.body_sha256 != item.get("body_sha256"):
            problems.append(f"{ex_id}: manifest body hash differs from the report")
            continue
        if ex.body_file:
            body = store.load_body(ex)
            if sha256(body).hexdigest() != ex.body_sha256:
                problems.append(f"{ex_id}: stored body bytes no longer match their hash")

    return {
        "exchanges_declared": len(declared),
        "exchanges_checked": checked,
        "manifest_hash_matches": bool(not problems or "manifest" not in " ".join(problems)),
        "problems": problems,
        "verified": not problems,
    }

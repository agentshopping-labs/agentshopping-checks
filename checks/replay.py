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

    loader = store.load_body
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
        "comparison": comparison,
        "all_identical": all(c["identical"] for c in comparison),
        "replayed_results": [r.to_dict() for r in results],
    }

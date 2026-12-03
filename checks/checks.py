"""Pure evaluation functions. They never perform network access.

Live runs and offline replays must call the same functions with the same
captured exchanges and therefore reach the same verdicts.
"""

from __future__ import annotations

import json
import urllib.robotparser
from collections.abc import Callable
from typing import Any

from .models import (
    CheckResult,
    Exchange,
    FAIL,
    INCONCLUSIVE,
    NOT_APPLICABLE,
    PASS,
    SubCheck,
    combine_verdicts,
)

BodyLoader = Callable[[Exchange], bytes]

TITLES = {
    "AR-FIND-01": "Public content must not be blocked from agents and crawlers",
    "AR-READ-01": "The expected answer must be present in the initial HTML",
    "AR-READ-02": "HTTP status codes must be accurate, including real 404s",
    "AR-ACT-10": "A product agents act on must expose at least one agent interface",
}


def _decode(exchange: Exchange, load_body: BodyLoader) -> str:
    return load_body(exchange).decode("utf-8", errors="replace")


def _error_observed(exchange: Exchange | None) -> str | None:
    if exchange is None:
        return "no exchange captured"
    if exchange.error:
        return exchange.error
    return None


# --- AR-FIND-01 -----------------------------------------------------------

def evaluate_find_01(
    task: dict[str, Any],
    robots_ex: Exchange | None,
    agent_ex: Exchange | None,
    load_body: BodyLoader,
) -> CheckResult:
    target_url = task["base_url"]
    agent_ua = task["agent_user_agent"]
    subs: list[SubCheck] = []

    # Evidence item 1: robots.txt rules evaluated for the declared agent.
    robots_verdict = INCONCLUSIVE
    robots_observed = ""
    if robots_ex is None:
        robots_observed = "robots.txt exchange missing"
    elif robots_ex.error:
        robots_observed = f"robots.txt fetch failed: {robots_ex.error}"
    elif robots_ex.status == 404:
        robots_verdict = PASS
        robots_observed = "no robots.txt published; no disallow rules exist"
    elif 200 <= (robots_ex.status or 0) < 300:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(_robots_url(task))
        rp.parse(_decode(robots_ex, load_body).splitlines())
        allowed = rp.can_fetch(agent_ua, target_url)
        if allowed:
            robots_verdict = PASS
            robots_observed = f"robots rules allow {agent_ua} on {target_url}"
        else:
            robots_verdict = FAIL
            robots_observed = f"robots rules disallow {agent_ua} on {target_url}"
    else:
        robots_observed = f"robots.txt returned status {robots_ex.status}"
    subs.append(
        SubCheck(
            name="robots_rules",
            scope=f"{_robots_url(task)} evaluated as {agent_ua}",
            expectation="declared agent is not disallowed from public content",
            observed=robots_observed,
            verdict=robots_verdict,
            exchange_ids=[robots_ex.id] if robots_ex else [],
        )
    )

    # Evidence item 2: a real fetch using the declared agent identity.
    agent_verdict = INCONCLUSIVE
    agent_observed = ""
    if agent_ex is None:
        agent_observed = "agent fetch exchange missing"
    elif agent_ex.error:
        agent_observed = f"agent fetch failed: {agent_ex.error} (timeout/error is never a red card)"
    elif agent_ex.status in (401, 403):
        agent_verdict = FAIL
        agent_observed = f"target responded {agent_ex.status} to the agent identity"
    elif 200 <= (agent_ex.status or 0) < 300:
        agent_verdict = PASS
        agent_observed = f"target returned {agent_ex.status} to the agent identity"
    else:
        agent_observed = f"target returned {agent_ex.status} to the agent identity"
    subs.append(
        SubCheck(
            name="agent_fetch",
            scope=f"{target_url} with User-Agent {agent_ua}",
            expectation="a request carrying the agent identity reaches public content",
            observed=agent_observed,
            verdict=agent_verdict,
            exchange_ids=[agent_ex.id] if agent_ex else [],
            notes="a generic client succeeding would not prove the agent passes network defenses",
        )
    )

    return CheckResult(
        requirement_id="AR-FIND-01",
        requirement_title=TITLES["AR-FIND-01"],
        verdict=combine_verdicts([s.verdict for s in subs]),
        sub_checks=subs,
    )


# --- AR-READ-01 -----------------------------------------------------------

def evaluate_read_01(
    task: dict[str, Any],
    task_ex: Exchange | None,
    load_body: BodyLoader,
) -> CheckResult:
    spec = task["task"]
    expect = spec["expect"]
    verdict = INCONCLUSIVE
    observed = ""
    if task_ex is None:
        observed = "task page exchange missing"
    elif task_ex.error:
        observed = f"task page fetch failed: {task_ex.error}"
    elif not (200 <= (task_ex.status or 0) < 300):
        observed = f"task page returned status {task_ex.status}"
    else:
        text = _decode(task_ex, load_body)
        matched = _match_expectation(text, expect)
        if matched:
            verdict = PASS
            observed = f"declared expected answer found in initial HTML ({expect['type']})"
        else:
            verdict = FAIL
            observed = (
                f"expected answer not found in initial HTML ({expect['type']}); "
                "page text existing does not prove the specified variant's answer exists"
            )
    sub = SubCheck(
        name="answer_in_initial_html",
        scope=spec["url"],
        expectation=f"{expect['type']}: {expect.get('value', '')[:120]}",
        observed=observed,
        verdict=verdict,
        exchange_ids=[task_ex.id] if task_ex else [],
    )
    return CheckResult(
        requirement_id="AR-READ-01",
        requirement_title=TITLES["AR-READ-01"],
        verdict=verdict,
        sub_checks=[sub],
    )


def _match_expectation(text: str, expect: dict[str, str]) -> bool:
    import re

    kind = expect["type"]
    value = expect["value"]
    if kind == "contains":
        return value in text
    if kind == "regex":
        return re.search(value, text, flags=re.MULTILINE) is not None
    if kind == "not_contains":
        return value not in text
    raise ValueError(f"unknown expectation type: {kind}")


# --- AR-READ-02 -----------------------------------------------------------

def evaluate_read_02(
    task: dict[str, Any],
    good_ex: Exchange | None,
    missing_ex: Exchange | None,
    all_exchanges: list[Exchange],
    load_body: BodyLoader,
) -> CheckResult:
    subs: list[SubCheck] = []

    good_verdict = INCONCLUSIVE
    good_observed = ""
    expected_status = task.get("expected_known_good_status", 200)
    if good_ex is None:
        good_observed = "known-good exchange missing"
    elif good_ex.error:
        good_observed = f"known-good fetch failed: {good_ex.error}"
    elif good_ex.status == expected_status or (
        expected_status == 200 and 200 <= (good_ex.status or 0) < 300
    ):
        good_verdict = PASS
        good_observed = f"known-good page returned {good_ex.status}"
    else:
        good_observed = f"known-good page returned {good_ex.status}, expected {expected_status}"
    subs.append(
        SubCheck(
            name="known_good_status",
            scope=task["base_url"],
            expectation=f"status {expected_status}",
            observed=good_observed,
            verdict=good_verdict,
            exchange_ids=[good_ex.id] if good_ex else [],
        )
    )

    missing_verdict = INCONCLUSIVE
    missing_observed = ""
    if missing_ex is None:
        missing_observed = "missing-path exchange missing"
    elif missing_ex.error:
        missing_observed = f"missing-path fetch failed: {missing_ex.error}"
    elif missing_ex.status == 404:
        missing_verdict = PASS
        missing_observed = "declared nonexistent path returned a real 404"
    elif 200 <= (missing_ex.status or 0) < 300:
        missing_verdict = FAIL
        missing_observed = (
            f"nonexistent path returned {missing_ex.status} (soft status code; "
            f"body sha256 {missing_ex.body_sha256})"
        )
    else:
        missing_observed = f"nonexistent path returned {missing_ex.status}"
    subs.append(
        SubCheck(
            name="missing_path_status",
            scope=task.get("nonexistent_url", "nonexistent path"),
            expectation="real 404 for a path the site owner confirms does not exist",
            observed=missing_observed,
            verdict=missing_verdict,
            exchange_ids=[missing_ex.id] if missing_ex else [],
        )
    )

    # 429 / Retry-After: report only what was observed; never induce rate limiting.
    rate_limited = [ex for ex in all_exchanges if ex.status == 429]
    if rate_limited:
        retry_after = rate_limited[0].headers.get("Retry-After", "not provided")
        rate_verdict = PASS
        rate_observed = f"observed 429 on {rate_limited[0].url}; Retry-After={retry_after}"
    else:
        rate_verdict = NOT_APPLICABLE
        rate_observed = "no 429 observed; rate limiting was not induced against the production site"
    subs.append(
        SubCheck(
            name="rate_limit_observation",
            scope="all captured exchanges",
            expectation="429 and Retry-After are only claimed when actually observed",
            observed=rate_observed,
            verdict=rate_verdict,
            exchange_ids=[ex.id for ex in rate_limited],
        )
    )

    return CheckResult(
        requirement_id="AR-READ-02",
        requirement_title=TITLES["AR-READ-02"],
        verdict=combine_verdicts([s.verdict for s in subs]),
        sub_checks=subs,
    )


# --- AR-ACT-10 ------------------------------------------------------------

def evaluate_act_10(
    task: dict[str, Any],
    act_exchanges: list[Exchange],
    load_body: BodyLoader,
) -> CheckResult:
    if task.get("profile") == "info":
        return CheckResult(
            requirement_id="AR-ACT-10",
            requirement_title=TITLES["AR-ACT-10"],
            verdict=NOT_APPLICABLE,
            sub_checks=[],
            notes="declared profile is informational; ACT requirements do not apply",
        )

    subs: list[SubCheck] = []
    for ex in act_exchanges:
        kind = "mcp" if ex.url.rstrip("/").endswith("/mcp") else "openapi"
        verdict = INCONCLUSIVE
        observed = ""
        if ex.error:
            observed = f"probe failed: {ex.error}"
        elif ex.status == 404:
            observed = f"{ex.url} returned 404; interface not present at this path"
        elif 500 <= (ex.status or 0) < 600:
            verdict = FAIL
            observed = f"{ex.url} returned {ex.status}; interface exists but is broken"
        elif kind == "openapi" and 200 <= (ex.status or 0) < 300:
            try:
                json.loads(_decode(ex, load_body))
                verdict = PASS
                observed = f"{ex.url} returned {ex.status} with a machine-readable contract"
            except json.JSONDecodeError:
                observed = f"{ex.url} returned {ex.status} but body is not valid JSON"
        elif kind == "mcp" and (ex.status in (200, 400, 405, 406)):
            verdict = PASS
            observed = (
                f"{ex.url} answered {ex.status}; an MCP endpoint is present "
                "(full initialize handshake is outside this probe's scope)"
            )
        else:
            observed = f"{ex.url} returned {ex.status}"
        subs.append(
            SubCheck(
                name=f"probe_{kind}",
                scope=ex.url,
                expectation="at least one agent-executable interface responds",
                observed=observed,
                verdict=verdict,
                exchange_ids=[ex.id],
            )
        )

    cli = task.get("cli_evidence")
    if cli:
        subs.append(
            SubCheck(
                name="declared_cli",
                scope=cli.get("name", "CLI"),
                expectation="owner-provided evidence of an agent-executable CLI",
                observed=cli.get("verification", "declared in task scope"),
                verdict=PASS,
            )
        )

    if not subs:
        return CheckResult(
            requirement_id="AR-ACT-10",
            requirement_title=TITLES["AR-ACT-10"],
            verdict=INCONCLUSIVE,
            sub_checks=[],
            notes="no probes configured and no CLI evidence; absence of MCP is not itself a failure",
        )

    return CheckResult(
        requirement_id="AR-ACT-10",
        requirement_title=TITLES["AR-ACT-10"],
        verdict=combine_verdicts([s.verdict for s in subs]),
        sub_checks=subs,
        notes="'not found' everywhere with no CLI evidence is inconclusive, not failure",
    )


def _robots_url(task: dict[str, Any]) -> str:
    base = task["base_url"].rstrip("/")
    return f"{base}/robots.txt"

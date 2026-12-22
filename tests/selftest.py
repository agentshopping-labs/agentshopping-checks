"""Deterministic self-test on synthetic evidence. No network access is made."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from checks.checks import (  # noqa: E402
    evaluate_act_10,
    evaluate_find_01,
    evaluate_read_01,
    evaluate_read_02,
)
from checks.models import (  # noqa: E402
    Exchange,
    FAIL,
    INCONCLUSIVE,
    NOT_APPLICABLE,
    PASS,
    combine_verdicts,
)

NOW = "2026-12-03T10:00:00Z"


def ex(
    ex_id: str,
    url: str,
    *,
    ua: str = "agent",
    status: int | None = 200,
    body: bytes = b"",
    error: str | None = None,
    headers: dict | None = None,
) -> tuple[Exchange, dict[str, bytes]]:
    bodies: dict[str, bytes] = {}
    if body:
        bodies[f"{ex_id}.body"] = body
    return (
        Exchange(
            id=ex_id,
            method="GET",
            url=url,
            user_agent=ua,
            requested_at=NOW,
            status=status,
            headers=headers or {},
            body_file=f"{ex_id}.body" if body else None,
            body_sha256="x" if body else None,
            body_length=len(body),
            error=error,
        ),
        bodies,
    )


class FakeLoader:
    def __init__(self, bodies: dict[str, bytes]):
        self.bodies = bodies

    def __call__(self, exchange: Exchange) -> bytes:
        return self.bodies.get(exchange.body_file, b"") if exchange.body_file else b""


def main() -> int:
    failures: list[str] = []
    ran = [0]

    def check(name: str, got, want) -> None:
        ran[0] += 1
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    # 1. FIND-01: robots allows + agent fetch passes.
    robots, b1 = ex("r1", "https://x.test/robots.txt", body=b"User-agent: *\nAllow: /\n")
    agent, b2 = ex("a1", "https://x.test/", ua="GPTBot/1.0", status=200, body=b"ok")
    task = {
        "base_url": "https://x.test/",
        "agent_user_agent": "GPTBot/1.0",
    }
    bodies = {**b1, **b2}
    res = evaluate_find_01(task, robots, agent, FakeLoader(bodies))
    check("find01 happy", res.verdict, PASS)

    # 2. FIND-01: robots disallow -> FAIL.
    robots_bad, b3 = ex("r2", "https://x.test/robots.txt", body=b"User-agent: GPTBot\nDisallow: /\n")
    res = evaluate_find_01(task, robots_bad, agent, FakeLoader({**b3, **b2}))
    check("find01 disallow", res.verdict, FAIL)

    # 3. FIND-01: timeout on agent fetch -> INCONCLUSIVE, never FAIL.
    agent_to, b4 = ex("a2", "https://x.test/", ua="GPTBot/1.0", status=None, error="timeout")
    res = evaluate_find_01(task, robots, agent_to, FakeLoader(b1))
    check("find01 timeout", res.verdict, INCONCLUSIVE)

    # 4. READ-01: expected answer present / absent.
    task1 = {"task": {"url": "https://x.test/p", "expect": {"type": "contains", "value": "9 in stock"}}}
    page, b5 = ex("p1", "https://x.test/p", body=b"<html>9 in stock</html>")
    check("read01 present", evaluate_read_01(task1, page, FakeLoader(b5)).verdict, PASS)
    page_bad, b6 = ex("p2", "https://x.test/p", body=b"<html>sold out</html>")
    check("read01 absent", evaluate_read_01(task1, page_bad, FakeLoader(b6)).verdict, FAIL)

    # 5. READ-02: real 404 vs soft 200.
    good, b7 = ex("g1", "https://x.test/", status=200, body=b"home")
    miss, _ = ex("m1", "https://x.test/nope", status=404)
    task2 = {"base_url": "https://x.test/", "nonexistent_url": "https://x.test/nope"}
    res = evaluate_read_02(task2, good, miss, [good, miss], FakeLoader(b7))
    check("read02 real404", res.verdict, PASS)
    soft, b8 = ex("m2", "https://x.test/nope", status=200, body=b"not found page")
    res = evaluate_read_02(task2, good, soft, [good, soft], FakeLoader({**b7, **b8}))
    check("read02 soft200", res.verdict, FAIL)

    # 6. ACT-10: info profile -> N/A; product with MCP present -> PASS; nothing found -> INCONCLUSIVE.
    check("act10 info", evaluate_act_10({"profile": "info"}, [], FakeLoader({})).verdict, NOT_APPLICABLE)
    mcp, b9 = ex("mcp1", "https://x.test/mcp", status=405, body=b'{"jsonrpc":"2.0"}')
    task3 = {"profile": "product", "act_probes": ["/mcp"]}
    check("act10 mcp", evaluate_act_10(task3, [mcp], FakeLoader(b9)).verdict, PASS)
    absent, _ = ex("mcp2", "https://x.test/mcp", status=404)
    res = evaluate_act_10(task3, [absent], FakeLoader({}))
    check("act10 absent", res.verdict, INCONCLUSIVE)

    # 7. combine semantics.
    check("combine n/a neutral", combine_verdicts([PASS, NOT_APPLICABLE]), PASS)
    check("combine fail wins", combine_verdicts([PASS, FAIL, INCONCLUSIVE]), FAIL)
    check("combine all na", combine_verdicts([NOT_APPLICABLE]), NOT_APPLICABLE)

    # 8. evidence integrity: a clean bundle verifies, a one-byte edit is caught.
    import json
    import tempfile
    from hashlib import sha256

    from checks.engine import _build_report
    from checks.replay import verify_evidence

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        body = b"home page"
        record = ex("i1", "https://x.test/", status=200, body=body)[0]
        rec = record
        rec.body_sha256 = sha256(body).hexdigest()
        (d / "exchanges.json").write_text(
            json.dumps({rec.id: rec.to_dict()}, indent=2), encoding="utf-8"
        )
        (d / (rec.id + ".body")).write_bytes(body)
        report = _build_report(
            {"base_url": "https://x.test/", "task": {"url": "https://x.test/", "expect": {"type": "contains", "value": "home"}},
             "agent_user_agent": "GPTBot/1.0"},
            [],
            str(d),
            [rec],
        )
        clean = verify_evidence(report, str(d))
        check("integrity clean", str(clean["verified"]), "True")
        check("integrity digest present", str(bool(clean["exchanges_declared"])), "True")
        (d / (rec.id + ".body")).write_bytes(body + b"x")
        dirty = verify_evidence(report, str(d))
        check("integrity tamper caught", str(dirty["verified"]), "False")

    # 9. gzip transport encoding is decoded for evaluation while raw bytes stay hashed.
    import gzip as _gzip
    from checks.httpfetch import EvidenceStore, decode_wire_body

    with tempfile.TemporaryDirectory() as tmp2:
        d2 = Path(tmp2)
        html = b"<html><title>Schema.org</title>Schema.org</html>"
        gz = _gzip.compress(html)
        (d2 / "g1.body").write_bytes(gz)
        gex = Exchange(
            id="g1", method="GET", url="https://schema.org/", user_agent="u",
            requested_at=NOW, status=200, headers={"content-encoding": "gzip"},
            body_file="g1.body", body_sha256=sha256(gz).hexdigest(),
            body_length=len(gz), error=None,
        )
        (d2 / "exchanges.json").write_text(
            json.dumps({gex.id: gex.to_dict()}, indent=2), encoding="utf-8"
        )
        store = EvidenceStore.open_readonly(str(d2))
        check("gzip raw bytes still hash",
              sha256(store.load_body(gex)).hexdigest(), sha256(gz).hexdigest())
        check("gzip decoded for evaluation", store.load_decoded_body(gex), html)
        t_gz = {"task": {"url": "https://schema.org/",
                         "expect": {"type": "contains", "value": "Schema.org"}}}
        check("read01 gzip answer found",
              evaluate_read_01(t_gz, gex, store.load_decoded_body).verdict, PASS)
        check("gzip magic fallback without header", decode_wire_body(gz, None), html)

    if failures:
        print("FAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print(f"all self-test checks passed ({ran[0]} assertions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

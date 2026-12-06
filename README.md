# AgentShopping Checks

**Independent checks against the MUST requirements of AgentReady v2.0.1.**
Results apply only to the declared test scope and captured evidence. This is not
an Ora score, an official certification, or an endorsement by Ora or Vercel.

The checker is the delivery engine behind a fixed-fee diagnostic service:
**one domain, one buyer-defined task, one retest after the fix ($300 upfront).**
It is deliberately not a scoring product, a certification authority, a public
leaderboard, or a hosted platform.

## Want this run on your own domain?

The checks are free to run yourself — that is the point of the repo.

If you would rather not wire it up, the same engine runs as a fixed-scope engagement:
one domain, one buyer-defined task, one retest after the fix, $300 upfront.
Send the domain and the task to contact@agentshopping.org and you get a written scope
before anything is billed.

Not a certification, not a score, not a ranking. No paid listings, no selling passes.

## What it checks

The upstream spec is pinned to commit
[`db79f107`](https://github.com/agentready-org/standard/tree/db79f1079afe1057380b1ab1cbb8409cdb158f3b)
(AgentReady v2.0.1, 24 requirements). This tool covers the four MUST-level
requirements:

| ID | Requirement | Scope discipline |
|---|---|---|
| `AR-FIND-01` | Public content must not be blocked from agents | `robots.txt` rules and a real agent-identity fetch are two separate evidence items |
| `AR-READ-01` | The expected answer is in the initial HTML | The buyer declares the task and expected answer; generic page text is not enough |
| `AR-READ-02` | Accurate HTTP status codes | Real 404 vs soft 200; 429/`Retry-After` is only claimed when observed, never induced |
| `AR-ACT-10` | At least one agent-executable interface | MCP or CLI; "not found" is inconclusive, not failure; informational sites are `not_applicable` |

Verdicts are `pass`, `fail`, `inconclusive`, or `not_applicable`. Timeouts and
network errors are never red cards; unknowns are never green.

## Usage

Zero third-party dependencies; Python 3 standard library only.

```bash
# 1. Live run: capture evidence and evaluate a scoped task
python3 cli.py run samples/task-agentshopping.json \
  --evidence-dir out/evidence --report out/report.json

# 2. Offline replay: same evidence must produce the same verdict,
#    and the stored bytes must still match the hashes in the report
python3 cli.py replay out/report.json --evidence-dir out/evidence
```

### Point it at your own domain

Copy `samples/task-agentshopping.json` and edit five fields — nothing else is
required:

```bash
cp samples/task-agentshopping.json my-task.json
```

| Field | What to put | Why it matters |
|---|---|---|
| `base_url` | your origin, e.g. `https://shop.example/` | robots rules and the agent-identity fetch are read from it |
| `profile` | `info` or `product` | only `product` runs the agent-interface probe; a content site is `not_applicable` |
| `agent_user_agent` | the crawler you care about, e.g. `GPTBot/1.0` | proves the named agent is not blocked, not that "some client got in" |
| `task.url` + `task.expect` | one page and the exact answer a buyer would ask for | `expect` is `{"type": "contains", "value": "..."}`; a page with no answer fails |
| `act_probes` | `["/mcp"]` or your CLI entry path (product only) | "not found" is `inconclusive`, never a red card |

```bash
python3 cli.py run my-task.json --evidence-dir out/evidence --report out/report.json
```

Nothing leaves your machine. The run makes four to six ordinary HTTP requests
as a named crawler, stores the raw bodies locally, and writes one JSON report.

### CI exit codes

- `0` — every applicable requirement passed with evidence
- `1` — at least one confirmed failure
- `2` — no confirmed failure, but checks are incomplete or errored

`replay` returns `2` when a verdict no longer matches, or when the evidence on
disk no longer matches the hashes recorded in the report.

### What a report contains

Every result carries `expectation`, `observed`, `verdict`, and the `exchange_ids`
it rests on. The report also embeds a digest per exchange (`body_sha256`,
`status`, `url`, `user_agent`, `requested_at`) plus `evidence_manifest_sha256`,
so a reviewer can confirm the cited bytes were not edited after capture — no
trust in the reporter required.

The same evidence replayed offline always yields the same verdict. A live
rescan of a changing website is not promised to match an earlier report.

## Samples

- `samples/task-agentshopping.json` — real run against our own informational site.
- `samples/synthetic-before-fix/` and `samples/synthetic-after-fix/` — fabricated
  storefront showing a `fail` → `pass` diagnostic after the fix. Regenerate with
  `python3 samples/build_synthetic_case.py`.
- `tests/selftest.py` — deterministic assertions over synthetic evidence.

## What this project will not do

- No weighted scores, grades, or rankings (the spec reserves those for Ora's scanner).
- No public naming of non-conforming third parties; customer reports are private.
- No paid listings, no selling passes, no removing failure records.
- No hosted monitoring or certification platform unless a paying customer asks for it.

## License

MIT for the checker code. The upstream AgentReady spec is MIT; its research
`data/` directory carries a separate CC BY 4.0 license.

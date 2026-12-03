"""Data model: verdicts, captured HTTP exchanges, check results, reports."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from typing import Any

# Verdicts are deliberately four-valued. There is no "unknown but green" path.
PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"
NOT_APPLICABLE = "not_applicable"

VERDICTS = (PASS, FAIL, INCONCLUSIVE, NOT_APPLICABLE)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Exchange:
    """One captured HTTP request/response pair, or a captured network error."""

    id: str
    method: str
    url: str
    user_agent: str
    requested_at: str
    elapsed_ms: int | None = None
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body_file: str | None = None
    body_sha256: str | None = None
    body_length: int | None = None
    error: str | None = None  # timeout / DNS failure / TLS failure etc.

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Exchange":
        return cls(**d)

    @property
    def ok(self) -> bool:
        return self.error is None and self.status is not None and 200 <= self.status < 300


@dataclass
class SubCheck:
    """One atomic observation inside a requirement check."""

    name: str
    scope: str
    expectation: str
    observed: str
    verdict: str
    exchange_ids: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SubCheck":
        return cls(**d)


@dataclass
class CheckResult:
    requirement_id: str
    requirement_title: str
    verdict: str
    sub_checks: list[SubCheck] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_id": self.requirement_id,
            "requirement_title": self.requirement_title,
            "verdict": self.verdict,
            "sub_checks": [s.to_dict() for s in self.sub_checks],
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CheckResult":
        return cls(
            requirement_id=d["requirement_id"],
            requirement_title=d["requirement_title"],
            verdict=d["verdict"],
            sub_checks=[SubCheck.from_dict(s) for s in d["sub_checks"]],
            notes=d.get("notes", ""),
        )


def combine_verdicts(verdicts: list[str]) -> str:
    """Any confirmed failure wins; otherwise any inconclusive; N/A is neutral."""
    applicable = [v for v in verdicts if v != NOT_APPLICABLE]
    if not applicable:
        return NOT_APPLICABLE
    if FAIL in applicable:
        return FAIL
    if INCONCLUSIVE in applicable:
        return INCONCLUSIVE
    return PASS

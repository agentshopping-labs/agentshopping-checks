"""Network layer and evidence persistence. Stdlib only; no JavaScript execution."""

from __future__ import annotations

import gzip
import json
import os
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

from .models import Exchange, sha256_bytes

DEFAULT_UA = "Mozilla/5.0 (compatible; AgentShoppingChecks/0.1)"


def _header_ci(headers: dict[str, str] | None, name: str) -> str | None:
    """Case-insensitive response-header lookup (servers vary in casing)."""
    if not headers:
        return None
    target = name.lower()
    for k, v in headers.items():
        if k.lower() == target:
            return v
    return None


def decode_wire_body(raw: bytes, exchange: Exchange | None = None) -> bytes:
    """Decode transport compression for *evaluation only*.

    Evidence on disk and ``body_sha256`` stay the raw wire bytes (that is what
    integrity verification hashes); this is the single place that turns them
    into the bytes an agent/browser would actually see. Uses the declared
    Content-Encoding (case-insensitive) with magic-byte fallback, so evidence
    captured before this fix replays identically. Unknown/broken encoding is
    returned raw rather than raising, so a fetch never crashes evaluation.
    """
    if not raw:
        return raw
    encoding = ""
    if exchange is not None:
        encoding = (_header_ci(exchange.headers, "Content-Encoding") or "").lower()
    gzip_magic = raw[:2] == b"\x1f\x8b"
    if not encoding:
        if gzip_magic:
            encoding = "gzip"
        elif raw[:2] in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
            encoding = "deflate"
    try:
        if "gzip" in encoding or gzip_magic:
            return gzip.decompress(raw)
        if "deflate" in encoding:
            try:
                return zlib.decompress(raw)
            except zlib.error:
                return zlib.decompress(raw, -zlib.MAX_WBITS)
    except Exception:
        return raw
    return raw


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EvidenceStore:
    """Holds exchanges in memory and persists response bodies to disk."""

    def __init__(self, evidence_dir: str | os.PathLike[str]):
        self.evidence_dir = Path(evidence_dir)
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.exchanges: dict[str, Exchange] = {}
        self._counter = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"ex{self._counter:03d}"

    def fetch(
        self,
        url: str,
        *,
        user_agent: str = DEFAULT_UA,
        method: str = "GET",
        timeout: int = 15,
        extra_headers: dict[str, str] | None = None,
    ) -> Exchange:
        ex_id = self._next_id()
        requested_at = utc_now_iso()
        headers = {"User-Agent": user_agent, "Accept": "*/*"}
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, headers=headers, method=method)
        started = time.monotonic()
        body = b""
        status: int | None = None
        resp_headers: dict[str, str] = {}
        error: str | None = None
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                resp_headers = {k: v for k, v in resp.headers.items()}
                body = resp.read()
        except urllib.error.HTTPError as exc:
            # HTTP errors are still valid observations (403/404/429...), not failures of the run.
            status = exc.code
            resp_headers = {k: v for k, v in (exc.headers or {}).items()}
            body = exc.read() or b""
        except TimeoutError:
            error = "timeout"
        except Exception as exc:  # DNS, TLS, connection reset — record, never raise into a verdict
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.monotonic() - started) * 1000)

        body_file = None
        body_hash = None
        if body:
            body_hash = sha256_bytes(body)
            body_file = f"{ex_id}.body"
            (self.evidence_dir / body_file).write_bytes(body)

        exchange = Exchange(
            id=ex_id,
            method=method,
            url=url,
            user_agent=user_agent,
            requested_at=requested_at,
            elapsed_ms=elapsed_ms,
            status=status,
            headers=resp_headers,
            body_file=body_file,
            body_sha256=body_hash,
            body_length=len(body),
            error=error,
        )
        self.exchanges[ex_id] = exchange
        return exchange

    def load_body(self, exchange: Exchange) -> bytes:
        """Raw stored wire bytes. Used by evidence-integrity hashing."""
        if not exchange.body_file:
            return b""
        return (self.evidence_dir / exchange.body_file).read_bytes()

    def load_decoded_body(self, exchange: Exchange) -> bytes:
        """Transport-decompressed bytes for verdict evaluation."""
        return decode_wire_body(self.load_body(exchange), exchange)

    def save_manifest(self) -> str:
        manifest = {ex_id: ex.to_dict() for ex_id, ex in self.exchanges.items()}
        path = self.evidence_dir / "exchanges.json"
        path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return str(path)

    @classmethod
    def open_readonly(cls, evidence_dir: str | os.PathLike[str]) -> "EvidenceStore":
        store = cls.__new__(cls)
        store.evidence_dir = Path(evidence_dir)
        store.exchanges = {}
        store._counter = 0
        manifest_path = store.evidence_dir / "exchanges.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for ex_id, data in manifest.items():
                store.exchanges[ex_id] = Exchange.from_dict(data)
            store._counter = len(store.exchanges)
        return store

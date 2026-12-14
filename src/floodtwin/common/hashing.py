"""Content hashes used for versions and manifests."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol


class _HasToDict(Protocol):
    def to_dict(self) -> dict[str, Any]: ...


def sha256_bytes(data: bytes) -> str:
    """Full hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    """Full hex SHA-256 digest of a file, read in chunks."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    """Deterministic SHA-256 of a JSON-serialisable object (keys sorted; non-JSON values via ``str``)."""
    payload = json.dumps(obj, sort_keys=True, default=str).encode("utf-8")
    return sha256_bytes(payload)


def make_run_id(spec: _HasToDict, timestamp_utc: datetime | None = None) -> str:
    """Traceable run id ``YYYYMMDDTHHMMSSZ_<8-char content hash>``.

    Args:
        spec: Anything with ``to_dict()`` (normally a ``ScenarioSpec``).
        timestamp_utc: Optional fixed timestamp (UTC) for reproducible tests; defaults to now.

    Returns:
        The run id string.
    """
    ts = timestamp_utc or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        raise ValueError(
            "timestamp_utc must be timezone-aware (UTC); naive timestamps are not allowed"
        )
    ts = ts.astimezone(timezone.utc)
    return f"{ts.strftime('%Y%m%dT%H%M%SZ')}_{sha256_json(spec.to_dict())[:8]}"

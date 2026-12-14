"""Deterministic IDs (docs/SDD.md section 4).

``pool_id`` and ``run_id`` are ``<name>-<first 10 hex of SHA-256>`` of a canonical JSON
encoding of the resolved config plus code-relevant inputs. Identical inputs give the
same ID on every machine.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

ID_HEX_LENGTH = 10
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def canonical_json(payload: Any) -> str:
    """JSON with sorted keys, no insignificant whitespace, and no NaN or infinity.

    The payload must already be JSON-compatible (dicts with string keys, lists,
    strings, numbers, booleans, None): anything else raises TypeError, so nothing is
    stringified by accident. Non-ASCII text is written as-is and hashed as UTF-8.
    """
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def content_hash(payload: Any) -> str:
    """Full SHA-256 hex digest of the canonical JSON of ``payload``."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def deterministic_id(name: str, payload: Any) -> str:
    """``<name>-<first 10 hex of the content hash>``."""
    if not _NAME_RE.fullmatch(name):
        raise ValueError(
            f"invalid id name {name!r}: use lower-case letters, digits, '-' and '_', "
            "starting with a letter or digit"
        )
    return f"{name}-{content_hash(payload)[:ID_HEX_LENGTH]}"

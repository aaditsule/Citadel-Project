"""Write a fully resolved config as deterministic YAML (``config.resolved.yaml``).

The output has no ``extends`` key, states every value explicitly, and is byte-identical
for equal configs: keys are sorted and line endings are always LF. It never contains
secrets, because secrets are not part of ``Config``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from alphaillusion.config.models import Config


def resolved_dict(cfg: Config) -> dict[str, Any]:
    """The config as plain JSON-compatible data, with dates as ISO strings."""
    return cfg.model_dump(mode="json", by_alias=True)


def dump_resolved(cfg: Config) -> str:
    """The resolved config as YAML text. Loading it back gives an equal ``Config``."""
    return yaml.safe_dump(
        resolved_dict(cfg), sort_keys=True, default_flow_style=False, allow_unicode=True
    )


def write_resolved(cfg: Config, path: str | Path) -> None:
    Path(path).write_text(dump_resolved(cfg), encoding="utf-8", newline="\n")

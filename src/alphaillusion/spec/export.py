"""Export the strategy spec as a JSON Schema file.

Reference: docs/STRATEGY_SPEC.md. The schema is generated from the pydantic models, is
committed as ``schemas/strategy_spec.v1.json``, and is what the LLM is shown. It
expresses the schema stage of validation only; rules that need the whole spec are
stated in its descriptions and enforced by ``validation.semantic_reasons``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from alphaillusion.spec.schema import SPEC_VERSION, StrategySpec

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_FILE_NAME = f"strategy_spec.v{SPEC_VERSION}.json"
DEFAULT_SCHEMA_PATH = Path("schemas") / SCHEMA_FILE_NAME


def _paragraphs(text: str) -> str:
    """Join the lines of each paragraph; docstrings are wrapped for the source file."""
    paragraphs = [" ".join(part.split()) for part in text.split("\n\n")]
    return "\n\n".join(p for p in paragraphs if p)


def _tidy(node: Any) -> Any:
    """Remove what pydantic adds that is not needed to validate or to read the schema.

    - ``title`` annotations, which only repeat key names.
    - ``discriminator`` blocks, an OpenAPI extension that is not a JSON Schema keyword;
      the ``oneOf`` beside each one already says the same.
    - Line breaks inside description paragraphs.
    """
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "title" and isinstance(value, str):
                continue
            if key == "discriminator" and "oneOf" in node:
                continue
            if key == "description" and isinstance(value, str):
                out[key] = _paragraphs(value)
            else:
                out[key] = _tidy(value)
        return out
    if isinstance(node, list):
        return [_tidy(item) for item in node]
    return node


def json_schema() -> dict[str, Any]:
    """The JSON Schema (draft 2020-12) of ``StrategySpec``."""
    schema: dict[str, Any] = _tidy(StrategySpec.model_json_schema())
    return {"$schema": JSON_SCHEMA_DIALECT, "title": f"Strategy spec v{SPEC_VERSION}", **schema}


def json_schema_text() -> str:
    """The schema file's exact content: two-space indent, LF line endings."""
    return json.dumps(json_schema(), indent=2, ensure_ascii=False) + "\n"


def export_json_schema(path: Path = DEFAULT_SCHEMA_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json_schema_text(), encoding="utf-8", newline="\n")

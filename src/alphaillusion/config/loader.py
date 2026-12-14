"""Load YAML config files, merge ``extends`` chains and validate the result.

Merge rules (docs/CONFIG.md section 2):

- Files named in ``extends`` are merged in the order listed; later files override
  earlier ones, and the extending file overrides them all.
- Mappings merge key by key, recursively. Any other value, lists included, is
  replaced whole.
- ``extends`` paths are relative to the config root: the nearest ancestor directory
  named ``configs``, or the file's own directory if there is none.
"""

from __future__ import annotations

from collections.abc import Hashable
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from alphaillusion.config.errors import ConfigError
from alphaillusion.config.models import Config

CONFIG_ROOT_NAME = "configs"
EXTENDS_KEY = "extends"


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of keeping the last one."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[Hashable] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in seen:
                raise ConfigError(
                    f"duplicate key {key!r} at line {key_node.start_mark.line + 1} "
                    f"of {key_node.start_mark.name}"
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def find_config_root(path: Path) -> Path:
    """The nearest ancestor directory named ``configs``, else the file's directory."""
    resolved = path.resolve()
    for parent in resolved.parents:
        if parent.name == CONFIG_ROOT_NAME:
            return parent
    return resolved.parent


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read config file {path}: {exc}") from exc
    try:
        loader = _UniqueKeyLoader(text)
        loader.name = str(path)
        try:
            data = loader.get_single_data()
        finally:
            loader.dispose()
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict) or not all(isinstance(k, str) for k in data):
        raise ConfigError(f"{path}: the top level must be a mapping with string keys")
    return data


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Return ``base`` overlaid with ``override``. Mappings merge; other values replace."""
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def _load_merged(path: Path, root: Path, chain: tuple[Path, ...]) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved in chain:
        cycle = " -> ".join(p.name for p in (*chain, resolved))
        raise ConfigError(f"circular `extends`: {cycle}")
    data = _read_yaml(resolved)
    parents = data.pop(EXTENDS_KEY, [])
    if isinstance(parents, str):
        parents = [parents]
    if not isinstance(parents, list) or not all(isinstance(p, str) for p in parents):
        raise ConfigError(f"{path}: `extends` must be a file name or a list of file names")
    merged: dict[str, Any] = {}
    for parent in parents:
        merged = deep_merge(merged, _load_merged(root / parent, root, (*chain, resolved)))
    return deep_merge(merged, data)


def load_raw(path: str | Path, config_root: str | Path | None = None) -> dict[str, Any]:
    """Read ``path`` and merge its ``extends`` chain, without validating."""
    path = Path(path)
    root = Path(config_root) if config_root is not None else find_config_root(path)
    return _load_merged(path, root, ())


def load_config(path: str | Path, config_root: str | Path | None = None) -> Config:
    """Load, merge and validate a config file.

    Raises ConfigError for a missing file, invalid YAML, a duplicate or unknown key,
    or any failed validation rule.
    """
    raw = load_raw(path, config_root)
    try:
        return Config.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"invalid config {path}:\n{exc}") from exc

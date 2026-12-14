"""Pydantic settings, config loader and resolved-config writer (docs/CONFIG.md)."""

from alphaillusion.config.env import EnvSettings, load_env
from alphaillusion.config.errors import ConfigError
from alphaillusion.config.loader import load_config, load_raw
from alphaillusion.config.models import (
    Config,
    DetectorConfig,
    GridConfig,
    LLMConfig,
    UniverseConfig,
)
from alphaillusion.config.resolved import dump_resolved, resolved_dict, write_resolved

__all__ = [
    "Config",
    "ConfigError",
    "DetectorConfig",
    "EnvSettings",
    "GridConfig",
    "LLMConfig",
    "UniverseConfig",
    "dump_resolved",
    "load_config",
    "load_env",
    "load_raw",
    "resolved_dict",
    "write_resolved",
]

"""Logging with secret redaction (docs/SDD.md section 13).

Console output is human-readable; a run can also write structured JSON lines to a
file in its run directory. Every handler installed here redacts the configured secret
values from the final text, including exception tracebacks and structured fields.

Log timestamps are wall-clock values. That is fine for logs; they never enter results.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import IO, Any

LOGGER_NAME = "alphaillusion"
REDACTED = "***REDACTED***"

_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class Redactor:
    """Replaces every occurrence of a secret value with a fixed marker."""

    def __init__(self, secrets: Iterable[str]) -> None:
        # Longest first, so a secret that contains another is replaced whole.
        self._secrets = sorted({s for s in secrets if s}, key=lambda s: (-len(s), s))

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        return text


class RedactingFormatter(logging.Formatter):
    """Human-readable lines with secrets removed."""

    def __init__(self, redactor: Redactor) -> None:
        super().__init__("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
        self._redact = redactor

    def format(self, record: logging.LogRecord) -> str:
        return self._redact(super().format(record))


class JsonLinesFormatter(logging.Formatter):
    """One JSON object per record, with secrets removed.

    Fields passed through ``extra=`` are included. Redaction runs on the serialised
    line, so it also covers values nested inside those fields.
    """

    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self._redact = redactor

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return self._redact(json.dumps(entry, default=str, ensure_ascii=False))


def setup_logging(
    secrets: Iterable[str] = (),
    *,
    level: int = logging.INFO,
    json_path: str | Path | None = None,
    console: IO[str] | None = None,
) -> logging.Logger:
    """Configure the package logger and return it.

    Replaces any handlers installed by an earlier call. ``secrets`` are the values to
    redact (``EnvSettings.secret_values()``). ``json_path`` adds a JSON-lines file.
    """
    redactor = Redactor(secrets)
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(level)
    logger.propagate = False

    stream = logging.StreamHandler(console if console is not None else sys.stderr)
    stream.setFormatter(RedactingFormatter(redactor))
    logger.addHandler(stream)

    if json_path is not None:
        path = Path(json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(JsonLinesFormatter(redactor))
        logger.addHandler(file_handler)
    return logger


def get_logger(name: str) -> logging.Logger:
    """A child of the package logger, e.g. ``get_logger("data.fetch")``."""
    return logging.getLogger(f"{LOGGER_NAME}.{name}")

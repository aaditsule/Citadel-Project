"""Secrets and the artifacts directory, from the process environment and ``.env``.

These are the only environment variables that change behaviour (docs/CONFIG.md
sections 1 and 3). Secrets are held as ``SecretStr`` so they do not appear in reprs,
logs or dumps, and they are never part of ``Config`` or any artifact.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, SecretStr

SECRET_VARIABLES = (
    "KITE_API_KEY",
    "KITE_API_SECRET",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GOOGLE_API_KEY",
)
ARTIFACTS_DIR_VARIABLE = "ALPHA_ARTIFACTS_DIR"
DEFAULT_ARTIFACTS_DIR = Path("artifacts")


class EnvSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kite_api_key: SecretStr | None = None
    kite_api_secret: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR

    def secret_values(self) -> list[str]:
        """Every configured secret value, for the log redactor. Handle with care."""
        values = []
        for name in SECRET_VARIABLES:
            secret: SecretStr | None = getattr(self, name.lower())
            if secret is not None:
                values.append(secret.get_secret_value())
        return values


def load_env(
    env_file: str | Path | None = ".env", environ: Mapping[str, str] | None = None
) -> EnvSettings:
    """Read secrets and ``ALPHA_ARTIFACTS_DIR``.

    The process environment takes precedence over ``env_file``. A missing file is not
    an error, and an empty value counts as unset. ``os.environ`` is never modified.
    """
    values: dict[str, str] = {}
    if env_file is not None and Path(env_file).is_file():
        values.update({k: v for k, v in dotenv_values(env_file).items() if v is not None})
    values.update(os.environ if environ is None else environ)

    fields: dict[str, object] = {
        name.lower(): SecretStr(values[name]) for name in SECRET_VARIABLES if values.get(name)
    }
    if values.get(ARTIFACTS_DIR_VARIABLE):
        fields["artifacts_dir"] = Path(values[ARTIFACTS_DIR_VARIABLE])
    return EnvSettings.model_validate(fields)

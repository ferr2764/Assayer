"""Configuration read from environment variables."""

import math
import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from assayer.errors import ConfigError

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class Config:
    project_root: Path
    home: Path
    project_python: str | None = None
    timeout: float = 60.0
    max_tokens: int = 16000
    pass_threshold: float = 1.0
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        root = Path(env.get("ASSAYER_PROJECT_ROOT") or ".").expanduser().resolve()
        if not root.is_dir():
            raise ConfigError(f"ASSAYER_PROJECT_ROOT is not a directory: {root}")

        timeout = _number(env, "ASSAYER_TIMEOUT", 60.0)
        if timeout <= 0:
            raise ConfigError("ASSAYER_TIMEOUT must be greater than 0")
        max_tokens = _number(env, "ASSAYER_MAX_TOKENS", 16000.0)
        if max_tokens < 1 or not max_tokens.is_integer():
            raise ConfigError("ASSAYER_MAX_TOKENS must be a positive whole number")
        threshold = _number(env, "ASSAYER_PASS_THRESHOLD", 1.0)
        if not 0 <= threshold <= 1:
            raise ConfigError("ASSAYER_PASS_THRESHOLD must be between 0 and 1")
        log_level = (env.get("ASSAYER_LOG_LEVEL") or "INFO").upper()
        if log_level not in LOG_LEVELS:
            raise ConfigError(f"ASSAYER_LOG_LEVEL must be one of {', '.join(LOG_LEVELS)}")

        return cls(
            project_root=root,
            home=root / Path(env.get("ASSAYER_HOME") or "evals").expanduser(),
            project_python=env.get("ASSAYER_PROJECT_PYTHON") or None,
            timeout=timeout,
            max_tokens=int(max_tokens),
            pass_threshold=threshold,
            log_level=log_level,
        )

    @property
    def runs_dir(self) -> Path:
        return self.home / "runs"

    @property
    def reports_dir(self) -> Path:
        return self.home / "reports"

    def resolve(self, path: str) -> Path:
        """Resolve a user-supplied path against the project root."""
        return self.project_root / Path(path).expanduser()

    def find_python(self) -> Path:
        """Locate the interpreter for func: targets.

        Symlinks are deliberately not resolved: a venv's python is one, and following it
        would lose the venv.
        """
        if self.project_python:
            if not any(sep in self.project_python for sep in "/\\"):
                found = shutil.which(self.project_python)
                python = Path(found) if found else self.resolve(self.project_python)
            else:
                python = self.resolve(self.project_python)
            if not python.is_file():
                raise ConfigError(f"ASSAYER_PROJECT_PYTHON does not exist: {python}")
            return python

        relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        python = self.project_root / ".venv" / relative
        if not python.is_file():
            raise ConfigError(
                f"No Python found at {python}. Create a .venv in the project, "
                "or set ASSAYER_PROJECT_PYTHON to the interpreter to use."
            )
        return python


def _number(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ConfigError(f"{name} must be a number, got {raw!r}")
    return value

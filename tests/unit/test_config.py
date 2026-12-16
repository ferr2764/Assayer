import os
from pathlib import Path

import pytest

from assayer.config import Config
from assayer.errors import ConfigError


def test_defaults(tmp_path: Path) -> None:
    config = Config.from_env({"ASSAYER_PROJECT_ROOT": str(tmp_path)})
    assert config.home == tmp_path.resolve() / "evals"
    assert (config.timeout, config.pass_threshold, config.log_level) == (60, 1, "INFO")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ASSAYER_TIMEOUT", "0"),
        ("ASSAYER_TIMEOUT", "soon"),
        ("ASSAYER_TIMEOUT", "nan"),
        ("ASSAYER_MAX_TOKENS", "0"),
        ("ASSAYER_MAX_TOKENS", "1.5"),
        ("ASSAYER_PASS_THRESHOLD", "1.5"),
        ("ASSAYER_LOG_LEVEL", "LOUD"),
        ("ASSAYER_PROJECT_ROOT", "/no/such/directory"),
    ],
)
def test_invalid_values(name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=name):
        Config.from_env({name: value})


def test_find_python_uses_project_venv(tmp_path: Path) -> None:
    config = Config.from_env({"ASSAYER_PROJECT_ROOT": str(tmp_path)})
    with pytest.raises(ConfigError, match="ASSAYER_PROJECT_PYTHON"):
        config.find_python()
    name = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    python = tmp_path.resolve() / ".venv" / name
    python.parent.mkdir(parents=True)
    python.touch()
    assert config.find_python() == python


def test_find_python_rejects_missing_override(tmp_path: Path) -> None:
    config = Config.from_env(
        {"ASSAYER_PROJECT_ROOT": str(tmp_path), "ASSAYER_PROJECT_PYTHON": "./nope"}
    )
    with pytest.raises(ConfigError, match="does not exist"):
        config.find_python()

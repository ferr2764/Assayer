import sys
from pathlib import Path

import pytest

from assayer.config import Config


@pytest.fixture
def fixtures() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def config(tmp_path: Path) -> Config:
    """A config whose project root is an empty temporary directory."""
    root = tmp_path.resolve()
    return Config(project_root=root, home=root / "evals", project_python=sys.executable, timeout=20)

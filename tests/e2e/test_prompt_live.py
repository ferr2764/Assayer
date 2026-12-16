"""Calls the real API. Costs a little, so it needs an explicit key."""

import os
from pathlib import Path

import pytest

from assayer.config import Config
from assayer.core.dataset import load_dataset
from assayer.core.runner import open_target, run_eval

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY"),
]


def test_prompt_run(config: Config, fixtures: Path) -> None:
    (config.project_root / "p.txt").write_text("Trả lời ngắn gọn: {input}", encoding="utf-8")
    target = open_target("prompt:p.txt@claude-haiku-5-5", config)
    try:
        result = run_eval(
            load_dataset(fixtures / "qa.jsonl"), target, ["exact_match"], config, limit=1
        )
    finally:
        target.close()
    case = result.cases[0]
    assert case.error is None
    assert case.score == 1
    assert case.tokens_in and case.tokens_out

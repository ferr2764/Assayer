from pathlib import Path
from typing import Any

import pytest

from assayer.core.compare import compare_runs
from assayer.errors import CompareError
from assayer.storage import CaseScore, RunResult

# The sample run scores: q001 1.0, q002 0.5, q003 1.0, q004 error, q005 None.


@pytest.fixture
def sample(fixtures: Path) -> RunResult:
    return RunResult.model_validate_json((fixtures / "run_qa_sample.json").read_bytes())


def changed(run: RunResult, **cases: dict[str, Any]) -> RunResult:
    copy = run.model_copy(deep=True)
    copy.cases = [case.model_copy(update=cases.get(case.id, {})) for case in copy.cases]
    return copy


def test_same_run_is_unchanged(sample: RunResult) -> None:
    result = compare_runs(sample, sample)
    assert [item.change for item in result.changes] == ["unchanged"] * 4 + ["unscored"]
    assert (result.mean_a, result.mean_b, result.delta) == (0.8333, 0.8333, 0)
    assert result.warnings == []


def test_classifies_changes(sample: RunResult) -> None:
    after = changed(
        sample,
        q001={"score": None, "error": "ValueError: boom", "scores": []},
        q002={"score": 1.0},
        q003={"score": 0.0},
        q004={"score": 0.0, "error": None},
    )
    result = compare_runs(sample, after)
    assert {item.after.id: item.change for item in result.changes} == {
        "q001": "regressed",
        "q002": "improved",
        "q003": "regressed",
        "q004": "improved",
        "q005": "unscored",
    }
    # Only q002 and q003 have a score on both sides.
    assert (result.num_scored_in_both, result.mean_a, result.mean_b) == (2, 0.75, 0.5)
    assert result.delta == -0.25


def test_warnings(sample: RunResult) -> None:
    other = [CaseScore(scorer="regex", score=1.0, reason="khớp")]
    after = changed(sample, q001={"scores": other})
    after.dataset.sha256 = "different"
    after.summary.pass_threshold = 0.5
    after.cases.pop()
    warnings = compare_runs(sample, after).warnings
    assert len(warnings) == 4
    for text, warning in zip(
        ["dataset", "1 and 0.5", "1 in run_a, 0 in run_b", "1 cases"], warnings, strict=True
    ):
        assert text in warning.en


def test_nothing_in_common(sample: RunResult) -> None:
    after = sample.model_copy(update={"cases": []})
    with pytest.raises(CompareError, match="no case id in common"):
        compare_runs(sample, after)

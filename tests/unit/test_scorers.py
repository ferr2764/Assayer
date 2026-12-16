import unicodedata
from typing import Any

import pytest

from assayer.core.dataset import Case
from assayer.core.scorers import SCORERS, check_scorers, scorer
from assayer.errors import ScorerError


@pytest.mark.parametrize(
    ("name", "output", "expected", "score"),
    [
        ("exact_match", "  Hà Nội\n", "Hà Nội", 1),
        ("exact_match", "hà nội", "Hà Nội", 0),
        ("exact_match", "x", None, None),
        ("exact_match", "4", 4, None),
        ("contains", "Đó là HÀ NỘI.", "Hà Nội", 1),
        ("contains", "Huế", "Hà Nội", 0),
        ("contains", unicodedata.normalize("NFD", "Hà Nội"), "Hà Nội", 1),
        ("contains", "x", None, None),
        ("regex", "mã số 123", r"\d{3}", 1),
        ("regex", "mã số", r"\d", 0),
        ("regex", "x", "(", None),
        ("regex", "x", None, None),
        ("json_valid", '{"a": 1}', None, 1),
        ("json_valid", "{a: 1}", None, 0),
        ("json_valid", "NaN", None, 0),
        ("json_match", '{"a": 1, "b": 3, "c": 0}', {"a": 1, "b": 2}, 0.5),
        ("json_match", '{"a": {"b": [1, 2]}}', {"a": {"b": [1, 2]}}, 1),
        ("json_match", '{"a": true}', {"a": 1}, 0),
        ("json_match", "{}", {"a": None}, 0),
        ("json_match", "[1]", {"a": 1}, 0),
        ("json_match", "oops", {"a": 1}, 0),
        ("json_match", "{}", {}, None),
        ("json_match", "{}", "text", None),
    ],
)
def test_scores(name: str, output: str, expected: Any, score: float | None) -> None:
    result = SCORERS[name](output, Case(id="a", input="x", expected=expected))
    assert result.score == score
    assert result.reason


def test_unknown_scorer_lists_available() -> None:
    with pytest.raises(ScorerError, match="nope.*json_valid"):
        check_scorers(["contains", "nope"])


def test_duplicate_registration() -> None:
    with pytest.raises(ValueError, match="already registered"):
        scorer("contains")(SCORERS["contains"])

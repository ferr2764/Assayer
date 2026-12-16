"""Rule-based scorers.

To add one, write a `(output, case) -> ScoreResult` function and decorate it with `@scorer`.
Reasons are in Vietnamese because they are part of the stored results.
"""

import json
import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from assayer.core.dataset import Case
from assayer.errors import ScorerError


@dataclass(frozen=True)
class ScoreResult:
    """`score` is between 0 and 1, or None if the scorer does not apply to the case."""

    score: float | None
    reason: str


ScorerFunc = Callable[[str, Case], ScoreResult]
SCORERS: dict[str, ScorerFunc] = {}


def scorer(name: str) -> Callable[[ScorerFunc], ScorerFunc]:
    def register(func: ScorerFunc) -> ScorerFunc:
        if name in SCORERS:
            raise ValueError(f"Scorer {name!r} is already registered")
        SCORERS[name] = func
        return func

    return register


def check_scorers(names: Iterable[str]) -> None:
    unknown = sorted(set(names) - SCORERS.keys())
    if unknown:
        raise ScorerError(
            f"Unknown scorer: {', '.join(unknown)}. Available: {', '.join(sorted(SCORERS))}"
        )


@scorer("exact_match")
def exact_match(output: str, case: Case) -> ScoreResult:
    if (skip := _needs(case, str, "chuỗi")) is not None:
        return skip
    matched = _normalize(output).strip() == _normalize(case.expected).strip()
    return ScoreResult(float(matched), "khớp" if matched else "không khớp")


@scorer("contains")
def contains(output: str, case: Case) -> ScoreResult:
    if (skip := _needs(case, str, "chuỗi")) is not None:
        return skip
    matched = _normalize(case.expected).casefold() in _normalize(output).casefold()
    return ScoreResult(
        float(matched), f"{'chứa' if matched else 'không chứa'} '{_short(case.expected)}'"
    )


@scorer("regex")
def regex(output: str, case: Case) -> ScoreResult:
    if (skip := _needs(case, str, "chuỗi")) is not None:
        return skip
    try:
        matched = re.search(case.expected, output) is not None
    except re.error as exc:
        return ScoreResult(None, f"regex không hợp lệ: {exc}")
    return ScoreResult(
        float(matched), f"{'khớp' if matched else 'không khớp'} regex '{_short(case.expected)}'"
    )


@scorer("json_valid")
def json_valid(output: str, case: Case) -> ScoreResult:
    try:
        _parse_json(output)
    except (ValueError, RecursionError):
        return ScoreResult(0.0, "không phải JSON hợp lệ")
    return ScoreResult(1.0, "JSON hợp lệ")


@scorer("json_match")
def json_match(output: str, case: Case) -> ScoreResult:
    if (skip := _needs(case, dict, "object")) is not None:
        return skip
    expected: dict[str, Any] = case.expected
    if not expected:
        return ScoreResult(None, "'expected' không có khóa nào")
    try:
        actual = _parse_json(output)
    except (ValueError, RecursionError):
        return ScoreResult(0.0, "không phải JSON hợp lệ")
    if not isinstance(actual, dict):
        return ScoreResult(0.0, "output không phải JSON object")
    hits = sum(key in actual and _json_equal(actual[key], expected[key]) for key in expected)
    return ScoreResult(hits / len(expected), f"khớp {hits}/{len(expected)} khóa")


def _needs(case: Case, kind: type, label: str) -> ScoreResult | None:
    if case.expected is None:
        return ScoreResult(None, "không có 'expected'")
    if not isinstance(case.expected, kind):
        return ScoreResult(None, f"'expected' không phải {label}")
    return None


def _normalize(text: str) -> str:
    """Make composed and decomposed Vietnamese diacritics compare equal."""
    return unicodedata.normalize("NFC", text)


def _short(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not valid JSON")


def _parse_json(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_constant)


def _json_equal(a: Any, b: Any) -> bool:
    """Compare JSON values. Plain == would treat true as 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_json_equal(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_json_equal, a, b))
    return bool(a == b)

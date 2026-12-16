"""Compare two runs case by case."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from math import isclose
from typing import Literal, NamedTuple

from assayer.errors import CompareError
from assayer.storage import CaseResult, RunResult

Change = Literal["improved", "regressed", "unchanged", "unscored"]


class Warn(NamedTuple):
    """English for the MCP client, Vietnamese for the report."""

    en: str
    vi: str


@dataclass(frozen=True)
class CaseChange:
    change: Change
    before: CaseResult
    after: CaseResult


@dataclass(frozen=True)
class Comparison:
    """`changes` covers the shared cases. The means cover those scored in both runs."""

    changes: list[CaseChange]
    num_scored_in_both: int
    mean_a: float | None
    mean_b: float | None
    delta: float | None
    warnings: list[Warn] = field(default_factory=list)

    def of(self, change: Change) -> list[CaseChange]:
        return [item for item in self.changes if item.change == change]


def compare_runs(a: RunResult, b: RunResult) -> Comparison:
    """Compare run b against the baseline run a."""
    before = {case.id: case for case in a.cases}
    changes = [
        CaseChange(_classify(before[case.id], case), before[case.id], case)
        for case in b.cases
        if case.id in before
    ]
    if not changes:
        raise CompareError(f"Runs {a.run_id} and {b.run_id} have no case id in common")

    pairs = [
        (item.before.score, item.after.score)
        for item in changes
        if item.before.score is not None and item.after.score is not None
    ]
    mean_a = mean_b = delta = None
    if pairs:
        raw_a = sum(pair[0] for pair in pairs) / len(pairs)
        raw_b = sum(pair[1] for pair in pairs) / len(pairs)
        mean_a, mean_b, delta = round(raw_a, 4), round(raw_b, 4), round(raw_b - raw_a, 4)
    return Comparison(changes, len(pairs), mean_a, mean_b, delta, _warnings(a, b, changes))


def _classify(before: CaseResult, after: CaseResult) -> Change:
    # An error ranks below any score: a case that starts crashing has regressed.
    rank_a, rank_b = _rank(before), _rank(after)
    if rank_a is None or rank_b is None:
        return "unscored"
    if isclose(rank_a, rank_b, abs_tol=1e-9):
        return "unchanged"
    return "improved" if rank_b > rank_a else "regressed"


def _rank(case: CaseResult) -> float | None:
    return -1.0 if case.error is not None else case.score


def _warnings(a: RunResult, b: RunResult, changes: Sequence[CaseChange]) -> list[Warn]:
    warnings = []
    if a.dataset.sha256 != b.dataset.sha256:
        warnings.append(
            Warn(
                "The runs used different dataset contents",
                "Hai run dùng dataset có nội dung khác nhau",
            )
        )
    old, new = a.summary.pass_threshold, b.summary.pass_threshold
    if old != new:
        warnings.append(
            Warn(
                f"The runs used different pass thresholds ({old:g} and {new:g}), "
                "so their pass rates are not comparable",
                f"Hai run dùng ngưỡng đạt khác nhau ({old:g} và {new:g}), "
                "nên không so sánh được tỉ lệ đạt",
            )
        )
    only_a, only_b = len(a.cases) - len(changes), len(b.cases) - len(changes)
    if only_a or only_b:
        warnings.append(
            Warn(
                f"Ignored cases found in one run only: {only_a} in run_a, {only_b} in run_b",
                f"Bỏ qua các case chỉ có ở một run: {only_a} ở run mốc, {only_b} ở run này",
            )
        )
    rescored = sum(
        bool(item.before.scores and item.after.scores)
        and {score.scorer for score in item.before.scores}
        != {score.scorer for score in item.after.scores}
        for item in changes
    )
    if rescored:
        warnings.append(
            Warn(
                f"{rescored} cases were scored with different scorers in the two runs",
                f"{rescored} case được chấm bằng scorer khác nhau ở hai run",
            )
        )
    return warnings

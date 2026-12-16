"""The interface between the runner and the things it can evaluate."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from assayer.core.dataset import Case
from assayer.storage import TargetInfo


@dataclass(frozen=True)
class TargetOutput:
    """`output` may accompany an `error` when the answer is incomplete; it is not scored."""

    output: str | None
    error: str | None
    latency_ms: int
    tokens_in: int | None = None
    tokens_out: int | None = None


class Target(Protocol):
    info: TargetInfo

    def estimate_tokens(self, cases: Sequence[Case]) -> int | None:
        """Roughly estimate the input tokens, or return None if the target uses none."""

    def call(self, value: Any) -> TargetOutput:
        """Run one case. Case failures go in `error`; TargetError aborts the run."""

    def close(self) -> None: ...

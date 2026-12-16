"""Run a target over a dataset and score the outputs."""

import json
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from assayer.config import Config
from assayer.core.dataset import Case, Dataset
from assayer.core.process import ProcessGroup
from assayer.core.scorers import SCORERS, check_scorers
from assayer.errors import ScorerError, TargetError
from assayer.storage import (
    CaseResult,
    CaseScore,
    DatasetInfo,
    RunResult,
    Summary,
    TagSummary,
    TargetInfo,
    is_truncated,
    make_run_id,
)

logger = logging.getLogger(__name__)

WORKER = Path(__file__).with_name("worker.py")
EXIT_GRACE_SECONDS = 2.0


@dataclass(frozen=True)
class TargetOutput:
    output: str | None
    error: str | None
    latency_ms: int
    tokens_in: int | None = None
    tokens_out: int | None = None


class Target(Protocol):
    info: TargetInfo

    def call(self, value: Any) -> TargetOutput:
        """Run one case. Case failures go in `error`; TargetError aborts the run."""

    def close(self) -> None: ...


def parse_target(text: str) -> TargetInfo:
    kind, _, rest = text.partition(":")
    if kind == "func" and re.fullmatch(r"[^\W\d]\w*(\.[^\W\d]\w*)+", rest):
        return TargetInfo(type="func", ref=rest, model=None)
    if kind == "prompt":
        ref, _, model = rest.rpartition("@")
        if ref and model:
            return TargetInfo(type="prompt", ref=ref, model=model)
    raise TargetError(
        f"Invalid target {text!r}. Use 'func:<module.function>' or 'prompt:<file>@<model>'"
    )


def open_target(text: str, config: Config) -> Target:
    info = parse_target(text)
    if info.type == "prompt":
        raise TargetError("prompt: targets are not supported yet. Use a func: target")
    return FuncTarget(info, config)


class FuncTarget:
    """Calls a function in a child process under the project's own interpreter."""

    def __init__(self, info: TargetInfo, config: Config) -> None:
        self.info = info
        self._timeout = config.timeout
        self._root = config.project_root
        module, _, function = info.ref.rpartition(".")
        self._args = [
            str(config.find_python()),
            str(WORKER),
            str(config.project_root),
            module,
            function,
        ]
        self._process: ProcessGroup | None = None

    def call(self, value: Any) -> TargetOutput:
        process = self._process or self._start()
        request = json.dumps({"input": value}).encode("ascii") + b"\n"
        timed_out = threading.Event()

        def expire() -> None:
            timed_out.set()
            process.kill()

        # Killing the group also unblocks the write and read below.
        timer = threading.Timer(self._timeout, expire)
        timer.daemon = True
        start = time.perf_counter()
        timer.start()
        try:
            line = _exchange(process.popen, request)
        finally:
            timer.cancel()
            timer.join()
        elapsed = round((time.perf_counter() - start) * 1000)

        if timed_out.is_set():
            self._discard()
            return TargetOutput(None, f"Timeout after {self._timeout:g}s", elapsed)
        if not line.endswith(b"\n"):
            # The worker closed its pipe, so it is exiting; let it, to get the real code.
            try:
                code: int | None = process.popen.wait(EXIT_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                code = None
            self._discard()
            return TargetOutput(None, f"Worker process exited unexpectedly (code {code})", elapsed)

        response = json.loads(line)
        if "refused" in response:
            raise TargetError(f"Cannot run func:{self.info.ref}: {response['refused']}")
        return TargetOutput(
            response.get("output"), response.get("error"), int(response["latency_ms"])
        )

    def close(self) -> None:
        if self._process is None:
            return
        # End of input lets the worker exit by itself, so the user's atexit hooks run.
        try:
            if self._process.popen.stdin is not None:
                self._process.popen.stdin.close()
            self._process.popen.wait(EXIT_GRACE_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            pass
        self._discard()

    def _start(self) -> ProcessGroup:
        env = dict(os.environ)
        # These describe Assayer's interpreter, not the project's.
        for name in ("VIRTUAL_ENV", "PYTHONHOME"):
            env.pop(name, None)
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            self._process = ProcessGroup(self._args, self._root, env)
        except OSError as exc:
            raise TargetError(f"Cannot start {self._args[0]}: {exc}") from exc
        return self._process

    def _discard(self) -> None:
        if self._process is not None:
            self._process.release()
            self._process = None


def _exchange(popen: subprocess.Popen[bytes], request: bytes) -> bytes:
    assert popen.stdin is not None and popen.stdout is not None
    try:
        popen.stdin.write(request)
        popen.stdin.flush()
        return popen.stdout.readline()
    except OSError:
        return b""


def run_eval(
    dataset: Dataset,
    target: Target,
    scorers: Sequence[str],
    config: Config,
    *,
    run_name: str | None = None,
    limit: int | None = None,
    cancelled: threading.Event | None = None,
) -> RunResult:
    """Run the target on each case in order. The caller saves the result and closes the target."""
    scorers = list(dict.fromkeys(scorers))
    cases = dataset.cases[:limit]
    check_scorers([*scorers, *(case.scorer for case in cases if case.scorer)])
    if not scorers and (missing := [case.id for case in cases if not case.scorer]):
        raise ScorerError(f"No scorer given, and these cases have none: {', '.join(missing[:5])}")

    created_at = datetime.now().astimezone().replace(microsecond=0)
    name = run_name or Path(target.info.ref).name
    results: list[CaseResult] = []
    for index, case in enumerate(cases, start=1):
        if cancelled is not None and cancelled.is_set():
            raise TargetError("Run cancelled")
        results.append(_run_case(case, target, scorers))
        logger.debug("Case %d/%d done: %s", index, len(cases), case.id)

    try:
        path = dataset.path.resolve().relative_to(config.project_root).as_posix()
    except ValueError:
        path = str(dataset.path)
    return RunResult(
        run_id=make_run_id(created_at, name),
        parent_run_id=None,
        run_name=name,
        created_at=created_at,
        dataset=DatasetInfo(path=path, sha256=dataset.sha256, num_cases=len(dataset.cases)),
        target=target.info,
        scorers=scorers,
        summary=summarize(results, config.pass_threshold),
        by_tag=summarize_tags(results),
        cases=results,
    )


def rescore(parent: RunResult, scorers: Sequence[str], config: Config) -> RunResult:
    """Score the stored outputs again as a new run, without calling the target.

    The scorers apply to every case, including those that had their own in the dataset.
    """
    scorers = list(dict.fromkeys(scorers))
    if not scorers:
        raise ScorerError("No scorer given")
    check_scorers(scorers)

    created_at = datetime.now().astimezone().replace(microsecond=0)
    results = []
    for old in parent.cases:
        scores: list[CaseScore] = []
        if old.error is None and old.output is not None:
            if is_truncated(old.output):
                reason = "output đã bị cắt khi lưu, không chấm lại được"
                scores = [CaseScore(scorer=name, score=None, reason=reason) for name in scorers]
            else:
                case = Case(id=old.id, input=old.input, expected=old.expected)
                scores = score_output(old.output, case, scorers)
        score = _mean([item.score for item in scores])
        results.append(old.model_copy(update={"scores": scores, "score": score}))
    return parent.model_copy(
        update={
            "run_id": make_run_id(created_at, parent.run_name),
            "parent_run_id": parent.run_id,
            "created_at": created_at,
            "scorers": scorers,
            "summary": summarize(results, config.pass_threshold),
            "by_tag": summarize_tags(results),
            "cases": results,
        }
    )


def _run_case(case: Case, target: Target, scorers: Sequence[str]) -> CaseResult:
    result = target.call(case.input)
    scores: list[CaseScore] = []
    if result.error is None and result.output is not None:
        scores = score_output(result.output, case, scorers)
    return CaseResult(
        id=case.id,
        input=case.input,
        expected=case.expected,
        output=result.output,
        scores=scores,
        score=_mean([item.score for item in scores]),
        tags=case.tags,
        latency_ms=result.latency_ms,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        error=result.error,
        meta=case.meta,
    )


def score_output(output: str, case: Case, scorers: Sequence[str]) -> list[CaseScore]:
    """Score with the case's own scorer if it has one, otherwise with the run's scorers."""
    scores = []
    for name in [case.scorer] if case.scorer else scorers:
        result = SCORERS[name](output, case)
        scores.append(CaseScore(scorer=name, score=result.score, reason=result.reason))
    return scores


def summarize(cases: Sequence[CaseResult], pass_threshold: float) -> Summary:
    scored = [case.score for case in cases if case.score is not None]
    passed = sum(score >= pass_threshold for score in scored)
    return Summary(
        num_cases=len(cases),
        num_scored=len(scored),
        num_errors=sum(case.error is not None for case in cases),
        mean_score=_rounded(_mean(scored)),
        pass_threshold=pass_threshold,
        pass_rate=_rounded(passed / len(scored)) if scored else None,
        total_latency_ms=sum(case.latency_ms for case in cases),
        total_tokens_in=_total([case.tokens_in for case in cases]),
        total_tokens_out=_total([case.tokens_out for case in cases]),
    )


def summarize_tags(cases: Sequence[CaseResult]) -> dict[str, TagSummary]:
    groups: dict[str, list[CaseResult]] = {}
    for case in cases:
        for tag in dict.fromkeys(case.tags):
            groups.setdefault(tag, []).append(case)
    return {
        tag: TagSummary(
            num_cases=len(group), mean_score=_rounded(_mean([case.score for case in group]))
        )
        for tag, group in groups.items()
    }


def _mean(values: Sequence[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def _total(values: Sequence[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)

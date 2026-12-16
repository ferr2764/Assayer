"""MCP tools: validate input, call core and storage, shape the answer."""

import functools
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, ParamSpec, TypeVar

import anyio.to_thread
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from assayer import storage
from assayer.config import Config
from assayer.core.compare import compare_runs
from assayer.core.dataset import load_dataset
from assayer.core.runner import open_target, rescore, run_eval
from assayer.errors import AssayerError
from assayer.report import render_report, write_report

CONFIRM_ABOVE_CASES = 200
MAX_LISTED_REGRESSIONS = 20

P = ParamSpec("P")
T = TypeVar("T")


class DatasetReport(BaseModel):
    num_cases: int
    required_fields: list[str]
    warnings: list[str]


class RunReport(BaseModel):
    run_id: str
    mean_score: float | None
    num_cases: int
    num_scored: int
    num_passed: int
    num_errors: int
    result_path: str
    warnings: list[str]


class ReportFile(BaseModel):
    report_path: str


class RunListItem(BaseModel):
    run_id: str
    run_name: str
    created_at: datetime
    mean_score: float | None


class Regression(BaseModel):
    id: str
    score_a: float | None
    score_b: float | None
    error_b: str | None
    reasons_b: list[str]


class CompareReport(BaseModel):
    mean_score_a: float | None
    mean_score_b: float | None
    delta: float | None
    num_compared: int
    num_scored_in_both: int
    num_improved: int
    num_regressed: int
    num_unchanged: int
    num_unscored: int
    regressed: list[Regression]
    warnings: list[str]


def _reports_errors(func: Callable[P, T]) -> Callable[P, T]:
    """Let the client read expected errors. The SDK hides the text of any other exception."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return func(*args, **kwargs)
        except AssayerError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def _save(result: storage.RunResult, config: Config, warnings: list[str]) -> RunReport:
    saved, path = storage.save_run(config.runs_dir, result)
    summary = saved.summary
    return RunReport(
        run_id=saved.run_id,
        mean_score=summary.mean_score,
        num_cases=summary.num_cases,
        num_scored=summary.num_scored,
        num_passed=sum(
            case.score is not None and case.score >= summary.pass_threshold for case in saved.cases
        ),
        num_errors=summary.num_errors,
        result_path=str(path),
        warnings=warnings,
    )


def register_tools(server: MCPServer, config: Config) -> None:
    @server.tool()
    @_reports_errors
    def eval_load_dataset(path: str) -> DatasetReport:
        """Check a JSONL eval dataset and report its size and any malformed lines.

        Relative paths are resolved from the project root. Use this before eval_run.
        """
        dataset = load_dataset(config.resolve(path))
        return DatasetReport(
            num_cases=len(dataset.cases),
            required_fields=["id", "input"],
            warnings=dataset.warnings,
        )

    @_reports_errors
    def run(
        cancelled: threading.Event,
        dataset: str,
        target: str,
        scorers: list[str],
        run_name: str | None,
        limit: int | None,
        confirm: bool,
    ) -> RunReport:
        data = load_dataset(config.resolve(dataset))
        opened = open_target(target, config)
        try:
            if len(data.cases) > CONFIRM_ABOVE_CASES and limit is None and not confirm:
                tokens = opened.estimate_tokens(data.cases)
                cost = f" (very roughly {tokens:,} input tokens, plus output)" if tokens else ""
                raise ToolError(
                    f"The dataset has {len(data.cases)} cases and the target would be called once "
                    f"for each{cost}. Set limit to try a few first, or confirm=true to run them "
                    "all."
                )
            result = run_eval(
                data,
                opened,
                scorers,
                config,
                run_name=run_name,
                limit=limit,
                cancelled=cancelled,
            )
        finally:
            opened.close()
        return _save(result, config, data.warnings)

    @server.tool()
    async def eval_run(
        dataset: str,
        target: str,
        scorers: list[str],
        run_name: str | None = None,
        limit: Annotated[int, Field(ge=1)] | None = None,
        confirm: bool = False,
    ) -> RunReport:
        """Run a target on every case of a dataset, score the outputs, and save the run.

        target: one of
        - 'func:<module.function>', a Python function in the project that takes the case input
          and returns a string. It executes project code with the user's permissions.
        - 'prompt:<file>@<model>', a text file containing {input}, sent to an Anthropic model,
          e.g. 'prompt:prompts/answer.txt@claude-haiku-5-5'. Every case is a paid API call.
        scorers: any of exact_match, contains, regex, json_valid, json_match. A case that names
        its own scorer uses that one instead.
        limit: run only the first N cases.
        confirm: must be true to run more than 200 cases without a limit. Ask the user first.
        """
        cancelled = threading.Event()
        work = functools.partial(run, cancelled, dataset, target, scorers, run_name, limit, confirm)
        try:
            # On cancellation the thread finishes its current case, then stops without saving.
            return await anyio.to_thread.run_sync(work, abandon_on_cancel=True)
        finally:
            cancelled.set()

    @server.tool()
    @_reports_errors
    def eval_score(run_id: str, scorers: list[str]) -> RunReport:
        """Score the saved outputs of a run again, without calling the target.

        Saves a new run and leaves the original unchanged. The scorers apply to every case,
        including cases that name their own scorer in the dataset. See eval_run for the names.
        """
        result = rescore(storage.load_run(config.runs_dir, run_id), scorers, config)
        truncated = sum(
            case.output is not None and storage.is_truncated(case.output) for case in result.cases
        )
        warnings = []
        if truncated:
            warnings.append(f"{truncated} cases were not scored: their saved output was truncated")
        return _save(result, config, warnings)

    @server.tool()
    @_reports_errors
    def eval_compare(run_a: str, run_b: str) -> CompareReport:
        """Compare run_b (the new run) against run_a (the baseline), matching cases by id.

        Mean scores cover only cases scored in both runs, so they can differ from each run's own
        mean. A case that starts failing with an error counts as regressed. Unscored cases had no
        applicable scorer in at least one run. Lists up to 20 regressed cases.
        """
        result = compare_runs(
            storage.load_run(config.runs_dir, run_a), storage.load_run(config.runs_dir, run_b)
        )
        regressed = result.of("regressed")
        return CompareReport(
            mean_score_a=result.mean_a,
            mean_score_b=result.mean_b,
            delta=result.delta,
            num_compared=len(result.changes),
            num_scored_in_both=result.num_scored_in_both,
            num_improved=len(result.of("improved")),
            num_regressed=len(regressed),
            num_unchanged=len(result.of("unchanged")),
            num_unscored=len(result.of("unscored")),
            regressed=[
                Regression(
                    id=item.after.id,
                    score_a=item.before.score,
                    score_b=item.after.score,
                    error_b=item.after.error,
                    reasons_b=[score.reason for score in item.after.scores],
                )
                for item in regressed[:MAX_LISTED_REGRESSIONS]
            ],
            warnings=[item.en for item in result.warnings],
        )

    @server.tool()
    @_reports_errors
    def eval_report(
        run_id: str, output: str | None = None, compare_with: str | None = None
    ) -> ReportFile:
        """Write a Markdown report of a run: summary, scores by tag, and cases to review.

        output: a .md path, relative to the project root. Defaults to the reports folder.
        compare_with: the id of a baseline run to compare this run against.
        The report quotes inputs and outputs, which may be sensitive.
        """
        run = storage.load_run(config.runs_dir, run_id)
        baseline = comparison = None
        if compare_with is not None:
            baseline = storage.load_run(config.runs_dir, compare_with)
            comparison = compare_runs(baseline, run)
        path = config.resolve(output) if output else config.reports_dir / f"{run_id}.md"
        write_report(path, render_report(run, baseline, comparison))
        return ReportFile(report_path=str(path))

    @server.tool()
    @_reports_errors
    def eval_list_runs(limit: Annotated[int, Field(ge=1)] = 20) -> list[RunListItem]:
        """List the most recent eval runs, newest first."""
        return [
            RunListItem(
                run_id=run.run_id,
                run_name=run.run_name,
                created_at=run.created_at,
                mean_score=run.summary.mean_score,
            )
            for run in storage.list_runs(config.runs_dir, limit)
        ]

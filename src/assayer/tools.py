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
from assayer.core.dataset import load_dataset
from assayer.core.runner import open_target, run_eval
from assayer.errors import AssayerError

CONFIRM_ABOVE_CASES = 200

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


class RunListItem(BaseModel):
    run_id: str
    run_name: str
    created_at: datetime
    mean_score: float | None


def _reports_errors(func: Callable[P, T]) -> Callable[P, T]:
    """Let the client read expected errors. The SDK hides the text of any other exception."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return func(*args, **kwargs)
        except AssayerError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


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
        if len(data.cases) > CONFIRM_ABOVE_CASES and limit is None and not confirm:
            raise ToolError(
                f"The dataset has {len(data.cases)} cases and the target would be called once for "
                "each. Set limit to try a few first, or confirm=true to run them all."
            )
        opened = open_target(target, config)
        try:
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
        saved, path = storage.save_run(config.runs_dir, result)
        summary = saved.summary
        return RunReport(
            run_id=saved.run_id,
            mean_score=summary.mean_score,
            num_cases=summary.num_cases,
            num_scored=summary.num_scored,
            num_passed=sum(
                case.score is not None and case.score >= summary.pass_threshold
                for case in saved.cases
            ),
            num_errors=summary.num_errors,
            result_path=str(path),
            warnings=data.warnings,
        )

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

        target: 'func:<module.function>', a Python function in the project that takes the case
        input and returns a string. It executes project code with the user's permissions.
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

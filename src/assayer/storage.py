"""The result schema, and the only code that reads or writes result files."""

import logging
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import BaseModel, ValidationError

from assayer.errors import StorageError

logger = logging.getLogger(__name__)

SCHEMA_VERSION: Final = "1.0"
MAX_TEXT_BYTES = 100 * 1024
TRUNCATION_MARK = "\n…[truncated by assayer]"


class DatasetInfo(BaseModel):
    path: str
    sha256: str
    num_cases: int


class TargetInfo(BaseModel):
    type: Literal["prompt", "func"]
    ref: str
    model: str | None
    template: str | None = None


class CaseScore(BaseModel):
    scorer: str
    score: float | None
    reason: str


class CaseResult(BaseModel):
    id: str
    input: Any
    expected: Any
    output: str | None
    scores: list[CaseScore]
    score: float | None
    tags: list[str]
    latency_ms: int
    tokens_in: int | None
    tokens_out: int | None
    error: str | None
    meta: dict[str, Any]


class Summary(BaseModel):
    num_cases: int
    num_scored: int
    num_errors: int
    mean_score: float | None
    pass_threshold: float
    pass_rate: float | None
    total_latency_ms: int
    total_tokens_in: int | None
    total_tokens_out: int | None


class TagSummary(BaseModel):
    num_cases: int
    mean_score: float | None


class RunResult(BaseModel):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    run_id: str
    parent_run_id: str | None
    run_name: str
    created_at: datetime
    dataset: DatasetInfo
    target: TargetInfo
    scorers: list[str]
    summary: Summary
    by_tag: dict[str, TagSummary]
    cases: list[CaseResult]


def make_run_id(created_at: datetime, run_name: str) -> str:
    slug = re.sub(r"[^\w-]+", "_", run_name)[:60].strip("_") or "run"
    return f"{created_at:%Y-%m-%dT%H-%M-%S}_{slug}"


def save_run(runs_dir: Path, run: RunResult) -> tuple[RunResult, Path]:
    """Write a run atomically and return it as stored.

    The stored run can differ from the input: long outputs are truncated, and the id gets a
    suffix if it is already taken.
    """
    cases = [
        case.model_copy(update={"output": _clean(case.output), "error": _clean(case.error)})
        for case in run.cases
    ]
    temp: Path | None = None
    try:
        runs_dir.mkdir(parents=True, exist_ok=True)
        run_id, suffix = run.run_id, 2
        while (path := _run_path(runs_dir, run_id)).exists():
            run_id, suffix = f"{run.run_id}_{suffix}", suffix + 1
        run = run.model_copy(update={"run_id": run_id, "cases": cases})

        # Same directory, so the rename stays on one filesystem.
        fd, name = tempfile.mkstemp(dir=runs_dir, prefix=".", suffix=".tmp")
        temp = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(run.model_dump_json(indent=2) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except OSError as exc:
        raise StorageError(f"Cannot write run to {runs_dir}: {exc.strerror or exc}") from exc
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return run, path


def load_run(runs_dir: Path, run_id: str) -> RunResult:
    path = _run_path(runs_dir, run_id)
    if not path.is_file():
        raise StorageError(f"Run not found: {run_id}")
    return _read(path)


def list_runs(runs_dir: Path, limit: int) -> list[RunResult]:
    """Return the newest runs first. Unreadable files are logged and skipped."""
    runs: list[RunResult] = []
    # Ids start with a timestamp, so the name order is the time order.
    for path in sorted(runs_dir.glob("[!.]*.json"), key=lambda p: p.name, reverse=True):
        if len(runs) >= limit:
            break
        try:
            runs.append(_read(path))
        except StorageError as exc:
            logger.warning("Skipping run: %s", exc)
    return runs


def _run_path(runs_dir: Path, run_id: str) -> Path:
    # The id comes from the client: never let it point outside runs_dir.
    if not re.fullmatch(r"[\w-]+", run_id):
        raise StorageError(f"Invalid run id: {run_id!r}")
    return runs_dir / f"{run_id}.json"


def _read(path: Path) -> RunResult:
    try:
        return RunResult.model_validate_json(path.read_bytes())
    except OSError as exc:
        raise StorageError(f"Cannot read {path.name}: {exc.strerror or exc}") from exc
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"]) or "file"
        raise StorageError(
            f"{path.name} does not match schema {SCHEMA_VERSION}: {where}: {error['msg']}"
        ) from exc


def is_truncated(text: str) -> bool:
    return text.endswith(TRUNCATION_MARK)


def _clean(text: str | None) -> str | None:
    """Make text encodable as UTF-8 and cap its size."""
    if text is None:
        return None
    data = text.encode("utf-8", "replace")
    if len(data) <= MAX_TEXT_BYTES:
        return data.decode("utf-8")
    keep = MAX_TEXT_BYTES - len(TRUNCATION_MARK.encode("utf-8"))
    return data[:keep].decode("utf-8", "ignore") + TRUNCATION_MARK

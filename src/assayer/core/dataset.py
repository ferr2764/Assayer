"""Load eval cases from a JSONL file."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

from pydantic import BaseModel, ConfigDict, ValidationError

from assayer.errors import DatasetError


class Case(BaseModel):
    model_config = ConfigDict(strict=True)

    id: str
    input: Any
    expected: Any = None
    scorer: str | None = None
    tags: list[str] = []
    meta: dict[str, Any] = {}


@dataclass
class Dataset:
    path: Path
    sha256: str
    cases: list[Case]
    warnings: list[str] = field(default_factory=list)


def load_dataset(path: Path) -> Dataset:
    """Read a dataset, skipping malformed lines with a warning.

    Raises DatasetError if the file is unreadable, has a duplicate id, or has no valid case.
    """
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
    except OSError as exc:
        raise DatasetError(f"Cannot read dataset {path}: {exc.strerror or exc}") from exc
    except UnicodeDecodeError as exc:
        raise DatasetError(f"Dataset {path} is not valid UTF-8") from exc

    cases: list[Case] = []
    warnings: list[str] = []
    first_seen: dict[str, int] = {}
    # Not splitlines(): it also splits on U+2028 and similar, which JSON strings may contain.
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            case = _parse_case(line)
        except _BadLineError as exc:
            warnings.append(f"Line {number}: {exc}; skipped")
            continue
        if case.id in first_seen:
            raise DatasetError(
                f"Duplicate id {case.id!r} on lines {first_seen[case.id]} and {number}"
            )
        first_seen[case.id] = number
        cases.append(case)

    if not cases:
        detail = f" ({'; '.join(warnings[:3])})" if warnings else ""
        raise DatasetError(f"Dataset {path} has no valid case{detail}")
    return Dataset(path, hashlib.sha256(raw).hexdigest(), cases, warnings)


class _BadLineError(Exception):
    pass


def _reject_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not valid JSON")


def _parse_case(line: str) -> Case:
    try:
        data = json.loads(line, parse_constant=_reject_constant)
        # Lone surrogates parse, but could never be written back out as UTF-8.
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError) as exc:
        raise _BadLineError("not valid JSON") from exc
    if not isinstance(data, dict):
        raise _BadLineError("not a JSON object")
    for name in ("id", "input"):
        if data.get(name) is None:
            raise _BadLineError(f"missing '{name}'")
    try:
        return Case.model_validate(data)
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"])
        raise _BadLineError(f"invalid '{where}': {error['msg']}") from exc

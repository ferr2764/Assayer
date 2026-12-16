import hashlib
from pathlib import Path

import pytest

from assayer.core.dataset import load_dataset
from assayer.errors import DatasetError


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "data.jsonl"
    path.write_bytes(text.encode("utf-8"))
    return path


def test_loads_fixture(fixtures: Path) -> None:
    path = fixtures / "qa.jsonl"
    dataset = load_dataset(path)
    assert [case.id for case in dataset.cases] == ["q001", "q002", "q003", "q004", "q005"]
    assert dataset.warnings == []
    assert dataset.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_skips_bad_lines_with_line_numbers(tmp_path: Path) -> None:
    lines = [
        '{"id": "a", "input": "x"}',
        "not json",
        "",
        '{"id": "b"}',
        '{"input": "x"}',
        "[1]",
        '{"id": "c", "input": "x", "tags": "oops"}',
        '{"id": "d", "input": NaN}',
        '{"id": "e", "input": "\\ud800"}',
    ]
    dataset = load_dataset(write(tmp_path, "\n".join(lines)))
    assert [case.id for case in dataset.cases] == ["a"]
    assert [warning.split(":")[0] for warning in dataset.warnings] == [
        f"Line {number}" for number in (2, 4, 5, 6, 7, 8, 9)
    ]
    assert "missing 'input'" in dataset.warnings[1]


def test_duplicate_id_stops(tmp_path: Path) -> None:
    path = write(tmp_path, '{"id": "a", "input": 1}\n{"id": "a", "input": 2}\n')
    with pytest.raises(DatasetError, match="lines 1 and 2"):
        load_dataset(path)


def test_accepts_bom_crlf_and_unicode_line_separator(tmp_path: Path) -> None:
    path = write(tmp_path, '﻿{"id": "a", "input": "x y"}\r\n{"id": "b", "input": "z"}\r\n')
    dataset = load_dataset(path)
    assert [case.input for case in dataset.cases] == ["x y", "z"]
    assert dataset.warnings == []


def test_unusable_files(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="Cannot read"):
        load_dataset(tmp_path / "missing.jsonl")
    with pytest.raises(DatasetError, match="no valid case"):
        load_dataset(write(tmp_path, "nope\n"))
    (tmp_path / "data.jsonl").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(DatasetError, match="UTF-8"):
        load_dataset(tmp_path / "data.jsonl")

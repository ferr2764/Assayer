import json
from datetime import datetime
from pathlib import Path

import pytest

from assayer import storage
from assayer.errors import StorageError
from assayer.storage import RunResult, list_runs, load_run, make_run_id, save_run


@pytest.fixture
def sample(fixtures: Path) -> RunResult:
    return RunResult.model_validate_json((fixtures / "run_qa_sample.json").read_bytes())


def test_round_trip_matches_fixture(tmp_path: Path, fixtures: Path, sample: RunResult) -> None:
    saved, path = save_run(tmp_path / "runs", sample)
    assert json.loads(path.read_bytes()) == json.loads(
        (fixtures / "run_qa_sample.json").read_bytes()
    )
    assert load_run(tmp_path / "runs", saved.run_id) == sample


def test_never_overwrites(tmp_path: Path, sample: RunResult) -> None:
    first, _ = save_run(tmp_path, sample)
    second, path = save_run(tmp_path, sample)
    assert second.run_id == f"{first.run_id}_2"
    assert load_run(tmp_path, second.run_id).run_id == path.stem


def test_interrupted_write_leaves_nothing(
    tmp_path: Path, sample: RunResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(storage.os, "replace", fail)
    with pytest.raises(StorageError, match="disk full"):
        save_run(tmp_path, sample)
    assert list(tmp_path.iterdir()) == []


def test_caps_output_size(tmp_path: Path, sample: RunResult) -> None:
    sample.cases[0].output = "ộ" * storage.MAX_TEXT_BYTES
    sample.cases[1].output = "lone \ud800 surrogate"
    saved, _ = save_run(tmp_path, sample)
    output = load_run(tmp_path, saved.run_id).cases[0].output
    assert output is not None
    assert len(output.encode("utf-8")) <= storage.MAX_TEXT_BYTES
    assert output.endswith(storage.TRUNCATION_MARK)


def test_list_is_newest_first_and_skips_unreadable(tmp_path: Path, sample: RunResult) -> None:
    assert list_runs(tmp_path / "missing", 5) == []
    for day in ("14", "16", "15"):
        save_run(tmp_path, sample.model_copy(update={"run_id": f"2026-12-{day}T00-00-00_x"}))
    (tmp_path / "2026-12-17T00-00-00_bad.json").write_text("{")
    (tmp_path / "2026-12-18T00-00-00_new.json").write_text('{"schema_version": "2.0"}')
    assert [run.run_id[8:10] for run in list_runs(tmp_path, 2)] == ["16", "15"]


@pytest.mark.parametrize("run_id", ["../secret", "a/b", "a\\b", "", "C:x"])
def test_rejects_ids_that_are_paths(tmp_path: Path, run_id: str) -> None:
    with pytest.raises(StorageError, match="Invalid run id"):
        load_run(tmp_path, run_id)


def test_run_id_is_a_safe_file_name() -> None:
    when = datetime(2026, 12, 16, 2, 40)
    assert make_run_id(when, "Trả lời: v2/a") == "2026-12-16T02-40-00_Trả_lời_v2_a"
    assert make_run_id(when, "???") == "2026-12-16T02-40-00_run"

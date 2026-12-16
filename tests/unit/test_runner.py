import json
import os
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from assayer.config import Config
from assayer.core.dataset import Case, Dataset, load_dataset
from assayer.core.runner import TargetOutput, open_target, parse_target, rescore, run_eval
from assayer.errors import ScorerError, TargetError
from assayer.storage import MAX_TEXT_BYTES, RunResult, TargetInfo, save_run

APP = """
import atexit, os, subprocess, sys, time
from pathlib import Path

atexit.register(lambda: Path("exited.txt").write_text("yes"))

def echo(text):
    return text

def noisy(text):
    print("printed Hà Nội")
    subprocess.run([sys.executable, "-c", "print('from a child')"], check=True)
    assert sys.stdin.read() == ""
    return text

def act(text):
    if text == "raise":
        raise ValueError("no answer")
    if text == "exit":
        sys.exit(3)
    if text == "crash":
        os._exit(7)
    if text == "number":
        return 4
    if text == "cwd":
        return os.getcwd()
    if text == "pid":
        return str(os.getpid())
    if text == "hang":
        code = (
            "import time, pathlib\\n"
            "while True:\\n"
            "    pathlib.Path('beat.txt').write_text(str(time.time()))\\n"
            "    time.sleep(0.05)\\n"
        )
        subprocess.Popen([sys.executable, "-c", code])
        while not os.path.exists("beat.txt"):
            time.sleep(0.01)
        time.sleep(600)
    return text
"""


@pytest.fixture
def project(config: Config) -> Config:
    (config.project_root / "app.py").write_text(APP, encoding="utf-8")
    (config.project_root / "needs.py").write_text("import not_installed_anywhere\n")
    return config


def dataset(*inputs: object) -> Dataset:
    cases = [Case(id=str(i), input=v, expected=v) for i, v in enumerate(inputs)]
    return Dataset(Path("data.jsonl"), "0" * 64, cases)


def run(config: Config, target: str, *inputs: object) -> RunResult:
    opened = open_target(target, config)
    try:
        return run_eval(dataset(*inputs), opened, ["exact_match"], config)
    finally:
        opened.close()


def test_parse_target() -> None:
    assert parse_target("func:app.chat.answer").ref == "app.chat.answer"
    prompt = parse_target("prompt:prompts/a@b.txt@claude-haiku-5-5")
    assert (prompt.ref, prompt.model) == ("prompts/a@b.txt", "claude-haiku-5-5")
    for bad in ("app.answer", "func:answer", "func:a..b", "func:a.b()", "prompt:a.txt", "x:y.z"):
        with pytest.raises(TargetError, match="Invalid target"):
            parse_target(bad)


def test_unicode_and_large_input(project: Config) -> None:
    result = run(project, "func:app.echo", "Hà Nội", "x" * 1_000_000)
    assert [case.score for case in result.cases] == [1, 1]
    assert result.cases[0].output == "Hà Nội"


def test_user_output_and_stdin_do_not_touch_the_protocol(project: Config) -> None:
    result = run(project, "func:app.noisy", "a", "b")
    assert [case.output for case in result.cases] == ["a", "b"]


def test_case_errors_do_not_stop_the_run(project: Config) -> None:
    result = run(project, "func:app.act", "raise", "exit", "crash", "number", "ok")
    errors = [case.error for case in result.cases]
    assert errors == [
        "ValueError: no answer",
        "SystemExit: 3",
        "Worker process exited unexpectedly (code 7)",
        "TypeError: expected str, got int",
        None,
    ]
    assert [case.score for case in result.cases] == [None, None, None, None, 1]
    assert (result.summary.num_errors, result.summary.num_scored) == (4, 1)
    assert result.summary.pass_rate == 1


def test_worker_is_reused_in_project_root_and_exits_cleanly(project: Config) -> None:
    result = run(project, "func:app.act", "cwd", "pid", "pid")
    cwd, first, second = [case.output for case in result.cases]
    assert cwd is not None and os.path.samefile(cwd, project.project_root)
    assert first == second
    assert (project.project_root / "exited.txt").read_text() == "yes"


def test_timeout_kills_the_whole_group(project: Config) -> None:
    result = run(replace(project, timeout=3), "func:app.act", "hang", "ok")
    assert result.cases[0].error == "Timeout after 3s"
    assert result.cases[1].output == "ok"
    beat = project.project_root / "beat.txt"
    before = beat.read_text()
    time.sleep(0.5)
    assert beat.read_text() == before, "the grandchild is still running"


def test_missing_library_is_a_case_error(project: Config) -> None:
    result = run(project, "func:needs.answer", "a", "b")
    expected = "ModuleNotFoundError: No module named 'not_installed_anywhere'"
    assert [case.error for case in result.cases] == [expected, expected]


@pytest.mark.parametrize(
    "target", ["func:os.getenv", "func:json.loads", "func:pydantic.create_model"]
)
def test_refuses_modules_outside_the_project(project: Config, target: str) -> None:
    with pytest.raises(TargetError, match="Cannot run"):
        run(project, target, "a")


def test_refuses_site_packages_inside_the_project(
    project: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = project.project_root / ".venv" / "Lib" / "site-packages"
    site.mkdir(parents=True)
    (site / "thirdparty.py").write_text("open('ran.txt', 'w')\ndef f(x): return x\n")
    monkeypatch.setenv("PYTHONPATH", str(site))
    with pytest.raises(TargetError, match="not part of the project"):
        run(project, "func:thirdparty.f", "a")
    assert not (project.project_root / "ran.txt").exists()


def test_prompt_target_is_not_supported_yet(config: Config) -> None:
    with pytest.raises(TargetError, match="not supported yet"):
        open_target("prompt:a.txt@model", config)


class FakeTarget:
    info = TargetInfo(type="func", ref="app.chat.answer", model=None)

    def __init__(self, outputs: list[TargetOutput]) -> None:
        self.outputs = iter(outputs)

    def call(self, value: object) -> TargetOutput:
        return next(self.outputs)

    def close(self) -> None: ...


def test_reproduces_the_sample_run(fixtures: Path, config: Config) -> None:
    """The fixture was written by hand from the spec, so this checks every aggregate."""
    sample = json.loads((fixtures / "run_qa_sample.json").read_bytes())
    target = FakeTarget(
        [TargetOutput(c["output"], c["error"], c["latency_ms"]) for c in sample["cases"]]
    )
    root = Path(__file__).resolve().parents[2]
    result = run_eval(
        load_dataset(fixtures / "qa.jsonl"),
        target,
        ["exact_match"],
        replace(config, project_root=root),
        run_name="qa_sample",
    )
    actual = json.loads(result.model_dump_json())
    for key in ("run_id", "created_at"):
        del actual[key], sample[key]
    assert actual == sample


def test_limit_scorer_checks_and_cancel(config: Config) -> None:
    data = dataset("a", "b", "c")
    ok = [TargetOutput("a", None, 1)] * 3
    result = run_eval(data, FakeTarget(ok), ["contains", "contains"], config, limit=2)
    assert (result.summary.num_cases, result.dataset.num_cases) == (2, 3)
    assert result.scorers == ["contains"]
    with pytest.raises(ScorerError, match="No scorer"):
        run_eval(data, FakeTarget(ok), [], config)
    with pytest.raises(ScorerError, match="Unknown"):
        run_eval(data, FakeTarget(ok), ["nope"], config)
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(TargetError, match="cancelled"):
        run_eval(data, FakeTarget(ok), ["contains"], config, cancelled=cancelled)


def test_rescore_applies_scorers_to_every_case(fixtures: Path, config: Config) -> None:
    parent = RunResult.model_validate_json((fixtures / "run_qa_sample.json").read_bytes())
    before = parent.model_copy(deep=True)
    result = rescore(parent, ["json_valid"], replace(config, pass_threshold=0.5))
    assert parent == before
    assert result.parent_run_id == parent.run_id
    assert result.run_id != parent.run_id
    # q001 is prose, q002 an object, q003 the number 4, q004 an error, q005 prose.
    assert [case.score for case in result.cases] == [0, 1, 1, None, 0]
    assert [case.output for case in result.cases] == [case.output for case in parent.cases]
    assert (result.summary.mean_score, result.summary.pass_threshold) == (0.5, 0.5)
    with pytest.raises(ScorerError, match="No scorer"):
        rescore(parent, [], config)


def test_rescore_skips_truncated_output(fixtures: Path, config: Config, tmp_path: Path) -> None:
    parent = RunResult.model_validate_json((fixtures / "run_qa_sample.json").read_bytes())
    parent.cases[0].output = "Hà Nội" + "x" * MAX_TEXT_BYTES
    saved, _ = save_run(tmp_path, parent)
    case = rescore(saved, ["contains"], config).cases[0]
    assert case.score is None
    assert "bị cắt" in case.scores[0].reason

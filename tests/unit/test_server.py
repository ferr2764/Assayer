"""Drive the tools through a real MCP client."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from assayer.config import Config
from assayer.server import create_server


def call(server: Any, name: str, **arguments: Any) -> Any:
    async def go() -> Any:
        async with Client(server) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(go())


def write_project(root: Path, cases: int) -> None:
    (root / "app.py").write_text("def answer(text):\n    return text.upper()\n")
    lines = [json.dumps({"id": str(i), "input": "a", "expected": "A"}) for i in range(cases)]
    (root / "qa.jsonl").write_text("\n".join([*lines, "broken"]))


def test_load_run_and_list(config: Config) -> None:
    write_project(config.project_root, 3)
    server = create_server(config)
    assert call(server, "eval_list_runs").structured_content == {"result": []}

    report = call(server, "eval_load_dataset", path="qa.jsonl").structured_content
    assert report["num_cases"] == 3
    assert report["warnings"] == ["Line 4: not valid JSON; skipped"]

    result = call(
        server, "eval_run", dataset="qa.jsonl", target="func:app.answer", scorers=["exact_match"]
    )
    assert not result.is_error, result.content
    report = result.structured_content
    assert (report["mean_score"], report["num_passed"]) == (1, 3)
    assert json.loads(Path(report["result_path"]).read_bytes())["run_id"] == report["run_id"]

    runs = call(server, "eval_list_runs").structured_content["result"]
    assert [run["run_id"] for run in runs] == [report["run_id"]]


def test_large_dataset_needs_confirm_or_limit(config: Config) -> None:
    write_project(config.project_root, 201)
    server = create_server(config)
    args = {"dataset": "qa.jsonl", "target": "func:app.answer", "scorers": ["exact_match"]}
    refused = call(server, "eval_run", **args)
    assert refused.is_error
    assert "201 cases" in refused.content[0].text
    assert "tokens" not in refused.content[0].text
    (config.project_root / "p.txt").write_text("Answer: {input}")
    prompt = call(server, "eval_run", **{**args, "target": "prompt:p.txt@claude-haiku-5-5"})
    assert "roughly 603 input tokens" in prompt.content[0].text
    assert not config.runs_dir.exists()
    assert call(server, "eval_run", **args, limit=1).structured_content["num_cases"] == 1
    assert call(server, "eval_run", **args, confirm=True).structured_content["num_cases"] == 201


def test_expected_errors_reach_the_client(config: Config) -> None:
    result = call(create_server(config), "eval_load_dataset", path="missing.jsonl")
    assert result.is_error
    assert "Cannot read dataset" in result.content[0].text


def test_over_stdio(config: Config) -> None:
    write_project(config.project_root, 1)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "assayer"],
        env={
            **os.environ,
            "ASSAYER_PROJECT_ROOT": str(config.project_root),
            "ASSAYER_PROJECT_PYTHON": sys.executable,
        },
    )
    result = call(
        params, "eval_run", dataset="qa.jsonl", target="func:app.answer", scorers=["exact_match"]
    )
    assert not result.is_error, result.content
    assert result.structured_content["mean_score"] == 1


def test_score_then_compare(config: Config) -> None:
    write_project(config.project_root, 2)
    server = create_server(config)
    first = call(
        server, "eval_run", dataset="qa.jsonl", target="func:app.answer", scorers=["exact_match"]
    ).structured_content
    second = call(
        server, "eval_score", run_id=first["run_id"], scorers=["json_valid"]
    ).structured_content
    assert second["run_id"] != first["run_id"]
    assert (second["mean_score"], second["warnings"]) == (0, [])

    report = call(
        server, "eval_compare", run_a=first["run_id"], run_b=second["run_id"]
    ).structured_content
    assert (report["mean_score_a"], report["mean_score_b"], report["delta"]) == (1, 0, -1)
    assert (report["num_regressed"], len(report["regressed"])) == (2, 2)
    assert "different scorers" in report["warnings"][0]

    written = call(
        server, "eval_report", run_id=second["run_id"], compare_with=first["run_id"]
    ).structured_content
    path = Path(written["report_path"])
    assert path == config.reports_dir / f"{second['run_id']}.md"
    assert "- Xấu đi: 2" in path.read_text(encoding="utf-8")

    missing = call(server, "eval_compare", run_a=first["run_id"], run_b="nope")
    assert missing.is_error
    assert "Run not found: nope" in missing.content[0].text

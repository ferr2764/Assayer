from pathlib import Path

import pytest

from assayer.core.compare import compare_runs
from assayer.errors import ReportError
from assayer.report import MARKER, MAX_CASES, render_report, write_report
from assayer.storage import RunResult


@pytest.fixture
def sample(fixtures: Path) -> RunResult:
    return RunResult.model_validate_json((fixtures / "run_qa_sample.json").read_bytes())


def test_report_sections(sample: RunResult) -> None:
    text = render_report(sample)
    assert "| Điểm trung bình | 0.83 |" in text
    assert "| Tỉ lệ đạt | 67% số case có điểm (ngưỡng 1) |" in text
    assert "| định dạng | 1 | 0.50 |" in text
    assert "| tự do | 1 | – |" in text
    # The error comes before the partial score. Passing and unscored cases are left out.
    headings = [line for line in text.splitlines() if line.startswith("### ")]
    assert headings == ["### q004: lỗi", "### q002: điểm 0.50"]
    assert "ValueError: no answer" in text
    assert "## So sánh" not in text


def test_comparison_section(sample: RunResult) -> None:
    after = sample.model_copy(deep=True)
    after.run_id = "new"
    after.cases[0].score = 0.0
    after.dataset.sha256 = "different"
    text = render_report(after, sample, compare_runs(sample, after))
    assert "| Run này | new | 0.50 |" in text
    assert "| Chênh lệch |  | -0.33 |" in text
    assert "- Xấu đi: 1" in text
    assert "| q001 | 1.00 | 0.00 | chứa 'Hà Nội' |" in text
    assert "dataset có nội dung khác nhau" in text


def test_untrusted_text_cannot_break_the_layout(sample: RunResult) -> None:
    case = sample.cases[1]
    case.id = "a|b\n# <script>"
    case.output = "```\n# fake heading\n````"
    text = render_report(sample)
    assert r"### a\|b \# \<script\>: điểm 0.50" in text
    assert "`````text\n```\n# fake heading\n````\n`````" in text


def test_shows_the_prompt(sample: RunResult) -> None:
    assert "## Prompt" not in render_report(sample)
    sample.target.template = "Trả lời: {input}"
    assert "## Prompt\n\n```text\nTrả lời: {input}\n```" in render_report(sample)


def test_limits_cases_and_text(sample: RunResult) -> None:
    case = sample.cases[1].model_copy(update={"output": "x" * 5000})
    sample.cases = [case] * (MAX_CASES + 5)
    text = render_report(sample)
    assert text.count("### q002") == MAX_CASES
    assert "Còn 5 case không hiển thị." in text
    assert "(còn 3000 ký tự)" in text


def test_write_only_replaces_reports(tmp_path: Path, sample: RunResult) -> None:
    path = tmp_path / "new" / "report.md"
    write_report(path, render_report(sample))
    write_report(path, f"{MARKER}\nsecond")
    assert path.read_text(encoding="utf-8") == f"{MARKER}\nsecond"

    readme = tmp_path / "README.md"
    readme.write_text("# Mine")
    with pytest.raises(ReportError, match="Not overwriting"):
        write_report(readme, MARKER)
    assert readme.read_text() == "# Mine"
    with pytest.raises(ReportError, match="end in .md"):
        write_report(tmp_path / "app.py", MARKER)

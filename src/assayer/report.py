"""Render a run as a Markdown report. The text is in Vietnamese, like the scorers' reasons."""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from assayer.core.compare import CaseChange, Comparison
from assayer.errors import ReportError
from assayer.storage import CaseResult, RunResult

MARKER = "<!-- assayer-report -->"
MAX_CASES = 50
MAX_TEXT_CHARS = 2000


def render_report(
    run: RunResult, baseline: RunResult | None = None, comparison: Comparison | None = None
) -> str:
    """Render the run, plus how it differs from the baseline if both extras are given."""
    parts = [MARKER, f"# Báo cáo eval: {_inline(run.run_name)}", _summary(run)]
    if run.target.template is not None:
        parts += ["## Prompt", _block(run.target.template)]
    if run.by_tag:
        parts += ["## Điểm theo tag", _tags(run)]
    if baseline is not None and comparison is not None:
        parts += ["## So sánh", _comparison(run, baseline, comparison)]
    parts += ["## Case cần xem lại", _failures(run)]
    return "\n\n".join(parts) + "\n"


def write_report(path: Path, text: str) -> None:
    """Write a report, replacing only a previous report."""
    if path.suffix.lower() != ".md":
        raise ReportError(f"The report path must end in .md: {path}")
    try:
        if path.exists():
            with path.open("rb") as file:
                if file.read(len(MARKER)) != MARKER.encode():
                    raise ReportError(f"Not overwriting {path}: it is not an Assayer report")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", errors="replace", newline="\n")
    except OSError as exc:
        raise ReportError(f"Cannot write report {path}: {exc.strerror or exc}") from exc


def _summary(run: RunResult) -> str:
    summary = run.summary
    rows = [
        ("Run", _inline(run.run_id)),
        ("Thời gian", run.created_at.isoformat(sep=" ")),
        ("Prompt" if run.target.type == "prompt" else "Hàm", _inline(run.target.ref)),
    ]
    if run.target.model:
        rows.append(("Model", _inline(run.target.model)))
    if run.parent_run_id:
        rows.append(("Chấm lại từ", _inline(run.parent_run_id)))
    rows += [
        ("Dataset", f"{_inline(run.dataset.path)} ({run.dataset.num_cases} case)"),
        ("Scorer", _inline(", ".join(run.scorers)) or "theo từng case"),
        ("Số case đã chạy", str(summary.num_cases)),
        ("Số case có điểm", str(summary.num_scored)),
        ("Số case lỗi", str(summary.num_errors)),
        ("Điểm trung bình", _score(summary.mean_score)),
        (
            "Tỉ lệ đạt",
            f"{_percent(summary.pass_rate)} số case có điểm (ngưỡng {summary.pass_threshold:g})",
        ),
        ("Tổng thời gian chạy", f"{summary.total_latency_ms / 1000:.1f} giây"),
    ]
    if summary.total_tokens_in is not None or summary.total_tokens_out is not None:
        tokens = f"{summary.total_tokens_in or 0} vào, {summary.total_tokens_out or 0} ra"
        rows.append(("Token", tokens))
    return _table(("", ""), rows)


def _tags(run: RunResult) -> str:
    return _table(
        ("Tag", "Số case", "Điểm trung bình"),
        [
            (_inline(tag), str(item.num_cases), _score(item.mean_score))
            for tag, item in run.by_tag.items()
        ],
    )


def _comparison(run: RunResult, baseline: RunResult, comparison: Comparison) -> str:
    delta = "–" if comparison.delta is None else f"{comparison.delta:+.2f}"
    parts = [
        _table(
            ("", "Run", "Điểm trung bình"),
            [
                ("Mốc", _inline(baseline.run_id), _score(comparison.mean_a)),
                ("Run này", _inline(run.run_id), _score(comparison.mean_b)),
                ("Chênh lệch", "", delta),
            ],
        ),
        f"Điểm trung bình ở đây chỉ tính trên {comparison.num_scored_in_both} case "
        "có điểm ở cả hai run.",
        "\n".join(
            [
                f"- Tốt lên: {len(comparison.of('improved'))}",
                f"- Xấu đi: {len(comparison.of('regressed'))}",
                f"- Không đổi: {len(comparison.of('unchanged'))}",
                f"- Không so sánh được: {len(comparison.of('unscored'))}",
            ]
        ),
    ]
    if comparison.warnings:
        parts.append("\n".join(f"> **Lưu ý:** {item.vi}.  " for item in comparison.warnings))
    regressed = comparison.of("regressed")
    if regressed:
        parts += ["### Case xấu đi", _regressions(regressed)]
        parts += _omitted(len(regressed))
    return "\n\n".join(parts)


def _regressions(items: list[CaseChange]) -> str:
    return _table(
        ("Case", "Trước", "Sau", "Lý do"),
        [
            (
                _inline(item.after.id),
                _score(item.before.score),
                "lỗi" if item.after.error is not None else _score(item.after.score),
                _inline(_cut(_reason(item.after), 200)),
            )
            for item in items[:MAX_CASES]
        ],
    )


def _failures(run: RunResult) -> str:
    failed = [
        case
        for case in run.cases
        if case.error is not None or (case.score is not None and case.score < 1)
    ]
    if not failed:
        return "Không có case nào bị lỗi hoặc có điểm dưới 1."
    # Worst first, so that the limit drops the least serious ones.
    failed.sort(key=lambda case: -1.0 if case.error is not None else case.score or 0.0)
    parts = [f"{len(failed)} case bị lỗi hoặc có điểm dưới 1, xếp từ nặng đến nhẹ."]
    parts += [_failure(case) for case in failed[:MAX_CASES]]
    parts += _omitted(len(failed))
    return "\n\n".join(parts)


def _failure(case: CaseResult) -> str:
    title = "lỗi" if case.error is not None else f"điểm {_score(case.score)}"
    parts = [f"### {_inline(case.id)}: {title}"]
    if case.error is None:
        parts.append(
            "\n".join(
                f"- {_inline(item.scorer)}: {_score(item.score)} ({_inline(item.reason)})"
                for item in case.scores
            )
        )
    parts += ["Input:", _block(case.input)]
    if case.expected is not None:
        parts += ["Kỳ vọng:", _block(case.expected)]
    if case.error is not None:
        parts += ["Lỗi:", _block(case.error)]
    else:
        parts += ["Output:", _block(case.output)]
    return "\n\n".join(parts)


def _omitted(total: int) -> list[str]:
    return [f"Còn {total - MAX_CASES} case không hiển thị."] if total > MAX_CASES else []


def _reason(case: CaseResult) -> str:
    return case.error if case.error is not None else "; ".join(s.reason for s in case.scores)


def _table(header: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> str:
    lines = [header, ("---",) * len(header), *rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def _inline(text: str) -> str:
    """Put untrusted text on one line, with Markdown and HTML syntax escaped."""
    return re.sub(r"([\\`*_\[\]<>|~&#])", r"\\\1", " ".join(text.split()))


def _block(value: Any) -> str:
    """Put untrusted text in a fence longer than any run of backticks inside it."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    text = _cut(text, MAX_TEXT_CHARS)
    longest = max((len(ticks) for ticks in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit]}… (còn {len(text) - limit} ký tự)"


def _score(value: float | None) -> str:
    return "–" if value is None else f"{value:.2f}"


def _percent(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"

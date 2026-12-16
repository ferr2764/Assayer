# Changelog

Định dạng theo [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), đánh số phiên bản theo [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.1] - 2026-12-16

Bản đầu tiên trên PyPI. Không thay đổi cách chấm điểm hay định dạng kết quả.

### Added

- Lệnh `assayer-mcp`, để chạy bằng `uvx assayer-mcp` mà không cần clone repo.
- Workflow tự động phát hành lên PyPI khi có tag mới.

## [0.1.0] - 2026-12-16

Bản phát hành đầu tiên. Tên package là `assayer-mcp`, tên import là `assayer`.

### Added

- Khung dự án: cấu hình package, công cụ kiểm tra chất lượng và tài liệu ban đầu.
- MCP server với các tool `eval_load_dataset`, `eval_run` và `eval_list_runs`.
- Tool `eval_score` chấm lại một run và `eval_compare` so sánh hai run.
- Tool `eval_report` xuất báo cáo Markdown.
- Target dạng `func:`, chạy trong tiến trình con bằng Python của dự án người dùng.
- Target dạng `prompt:`, gọi model Anthropic.
- Năm scorer: `exact_match`, `contains`, `regex`, `json_valid`, `json_match`.
- CI chạy ruff, mypy và unit test trên Linux và Windows.
- Dataset và kết quả mẫu trong `tests/fixtures/`.

[Unreleased]: https://github.com/ferr2764/Assayer/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/ferr2764/Assayer/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/ferr2764/Assayer/releases/tag/v0.1.0

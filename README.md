# Assayer

MCP server cho phép AI assistant (Claude Code, Claude Desktop và các client MCP khác) chạy bộ đánh giá (eval) lên prompt hoặc hàm Python, lưu kết quả và so sánh giữa các lần chạy.

> **Trạng thái:** mới có khung dự án, chưa có chức năng nào dùng được.

## Dự kiến cho v0.1.0

- Đọc dataset từ file JSONL ([ví dụ](tests/fixtures/qa.jsonl)).
- Chạy prompt hoặc hàm Python trên toàn bộ dataset.
- Chấm điểm bằng luật: `exact_match`, `contains`, `regex`, `json_valid`, `json_match`.
- Lưu kết quả thành JSON theo [định dạng cố định](SCHEMA.md).
- So sánh hai lần chạy và xuất báo cáo Markdown.

## Phát triển

Cần Python 3.11 trở lên và [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## Lưu ý an toàn

- Target dạng `func:` sẽ import và chạy mã Python trong dự án của bạn. Mã chạy trong tiến trình con, nhưng **đó không phải sandbox**: nó có đầy đủ quyền của bạn, gồm đọc, ghi file và truy cập mạng. Chỉ dùng với mã bạn tin tưởng.
- File kết quả và báo cáo chứa nguyên văn input và output. Nếu dataset có dữ liệu nhạy cảm, hãy thêm `evals/` vào `.gitignore`.

## Giấy phép

[MIT](LICENSE)

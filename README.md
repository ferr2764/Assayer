# Assayer

MCP server cho phép AI assistant (Claude Code, Claude Desktop và các client MCP khác) chạy bộ đánh giá (eval) lên prompt hoặc hàm Python, lưu kết quả và so sánh giữa các lần chạy.

> Cài bằng tên `assayer-mcp`. Package `assayer` trên PyPI là một dự án khác.

## Cài đặt

Chỉ cần có [uv](https://docs.astral.sh/uv/). Lệnh `uvx assayer-mcp` trong các cấu hình dưới đây tự tải Assayer về và chạy.

## Bắt đầu

Để eval hàm Python, dự án của bạn cần có `.venv`. Nếu dùng Python ở nơi khác, đặt thêm `ASSAYER_PROJECT_PYTHON`.

1. Đăng ký với Claude Code:

   ```bash
   claude mcp add --transport stdio assayer \
     --env ASSAYER_PROJECT_ROOT=/đường/dẫn/dự-án-của-bạn \
     -- uvx assayer-mcp
   ```

   Hoặc tạo file `.mcp.json` ở thư mục gốc dự án của bạn. Đừng ghi API key vào file này.

   ```json
   {
     "mcpServers": {
       "assayer": {
         "command": "uvx",
         "args": ["assayer-mcp"],
         "env": {"ASSAYER_PROJECT_ROOT": "/đường/dẫn/dự-án-của-bạn"}
       }
     }
   }
   ```

2. Viết dataset JSONL, mỗi dòng một case ([ví dụ đầy đủ](https://github.com/ferr2764/Assayer/blob/main/tests/fixtures/qa.jsonl)):

   ```json
   {"id": "q001", "input": "Thủ đô của Việt Nam là gì?", "expected": "Hà Nội", "scorer": "contains"}
   ```

3. Viết hàm nhận `input` và trả về chuỗi, ví dụ `answer` trong `app/chat.py`.

4. Nhờ Claude: "Chạy eval `evals/data/qa.jsonl` với target `func:app.chat.answer`, scorer `contains`".

### Eval một prompt

Tạo file template có chứa `{input}`, ví dụ `prompts/tra_loi.txt`:

```text
Trả lời ngắn gọn câu hỏi sau: {input}
```

Sau đó dùng target `prompt:prompts/tra_loi.txt@claude-haiku-5-5`. Cần đăng nhập bằng `ant auth login`, hoặc đặt `ANTHROPIC_API_KEY` trong môi trường của MCP server. Mỗi case là một lần gọi API có tính phí, nên hãy chạy thử với `limit` trước.

Kết quả được ghi vào `evals/runs/` theo [định dạng này](https://github.com/ferr2764/Assayer/blob/main/SCHEMA.md).

## Tool

| Tool | Công dụng |
|---|---|
| `eval_load_dataset` | Kiểm tra dataset, báo các dòng lỗi |
| `eval_run` | Chạy target, chấm điểm và lưu kết quả |
| `eval_score` | Chấm lại output đã lưu bằng scorer khác, tạo run mới |
| `eval_compare` | So sánh run mới với run gốc: case nào tốt lên, xấu đi |
| `eval_report` | Xuất báo cáo Markdown vào `evals/reports/`, có thể kèm so sánh với run khác |
| `eval_list_runs` | Liệt kê các run gần nhất |

## Scorer

| Scorer | Cách chấm |
|---|---|
| `exact_match` | Chuỗi bằng nhau, bỏ khoảng trắng đầu cuối |
| `contains` | Output chứa `expected`, không phân biệt hoa thường |
| `regex` | Output có đoạn khớp regex trong `expected` |
| `json_valid` | Output là JSON hợp lệ |
| `json_match` | Tỉ lệ khóa trong `expected` có giá trị khớp |

Case có trường `scorer` riêng sẽ dùng scorer đó thay cho danh sách truyền vào `eval_run`. Riêng `eval_score` áp dụng scorer được truyền vào cho mọi case.

## Cấu hình

Các biến môi trường nằm trong [.env.example](https://github.com/ferr2764/Assayer/blob/main/.env.example).

## Phát triển

Cần Python 3.11 trở lên và uv. Để Claude Code chạy bản trong repo, thay `uvx assayer-mcp` bằng `uv run --directory /đường/dẫn/Assayer python -m assayer`.

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest tests/unit
uv run pytest tests/e2e   # Gọi API thật, có tính phí. Tự bỏ qua nếu không có ANTHROPIC_API_KEY
```

## Lưu ý an toàn

- Target dạng `func:` sẽ import và chạy mã Python trong dự án của bạn. Mã chạy trong tiến trình con, nhưng **đó không phải sandbox**: nó có đầy đủ quyền của bạn, gồm đọc, ghi file và truy cập mạng. Chỉ dùng với mã bạn tin tưởng.
- File kết quả và báo cáo chứa nguyên văn prompt, input và output. Nếu chúng có dữ liệu nhạy cảm, hãy thêm `evals/` vào `.gitignore`.

## Giấy phép

[MIT](https://github.com/ferr2764/Assayer/blob/main/LICENSE)

# Assayer

[![PyPI](https://img.shields.io/pypi/v/assayer-mcp)](https://pypi.org/project/assayer-mcp/)
[![CI](https://github.com/ferr2764/Assayer/actions/workflows/ci.yml/badge.svg)](https://github.com/ferr2764/Assayer/actions/workflows/ci.yml)

MCP server cho phép AI assistant (Claude Code, Claude Desktop và các client MCP khác) chạy bộ đánh giá (eval) lên prompt hoặc hàm Python, lưu kết quả và so sánh giữa các lần chạy.

Khi sửa prompt hoặc code của chatbot, thử vài ví dụ rồi thấy "có vẻ tốt hơn" là chưa đủ. Assayer chạy cả bộ ví dụ, cho điểm từng case, và chỉ ra case nào tốt lên, case nào xấu đi.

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

5. Sửa hàm, chạy lại, rồi nhờ: "So sánh hai run vừa rồi và xuất báo cáo".

### Eval một prompt

Tạo file template có chứa `{input}`, ví dụ `prompts/tra_loi.txt`:

```text
Trả lời ngắn gọn câu hỏi sau: {input}
```

Sau đó dùng target `prompt:prompts/tra_loi.txt@claude-haiku-5-5`. Cần đăng nhập bằng `ant auth login`, hoặc đặt `ANTHROPIC_API_KEY` trong môi trường của MCP server. Mỗi case là một lần gọi API có tính phí, nên hãy chạy thử với `limit` trước.

Kết quả được ghi vào `evals/runs/` theo [định dạng này](https://github.com/ferr2764/Assayer/blob/main/SCHEMA.md).

## Dataset

Mỗi dòng là một JSON object:

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `id` | Có | Chuỗi, duy nhất trong dataset. Dùng để ghép case khi so sánh hai run |
| `input` | Có | Đầu vào đưa cho target |
| `expected` | Không | Đáp án kỳ vọng |
| `scorer` | Không | Scorer riêng cho case này |
| `tags` | Không | Mảng chuỗi, để xem điểm theo nhóm |
| `meta` | Không | Object tùy ý, được chép nguyên vào kết quả |

Dòng sai định dạng bị bỏ qua kèm cảnh báo. `id` trùng nhau thì báo lỗi và dừng.

## Tool

| Tool | Công dụng |
|---|---|
| `eval_load_dataset` | Kiểm tra dataset, báo các dòng lỗi |
| `eval_run` | Chạy target, chấm điểm và lưu kết quả |
| `eval_score` | Chấm lại output đã lưu bằng scorer khác, tạo run mới |
| `eval_compare` | So sánh run mới với run làm mốc: case nào tốt lên, xấu đi |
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

Scorer không áp dụng được, ví dụ `contains` khi case không có `expected`, cho điểm `null` và không tính vào trung bình.

## Đọc kết quả

- **Case lỗi không có điểm.** Điểm trung bình và tỉ lệ đạt chỉ tính trên các case có điểm, nên luôn xem kèm số case lỗi.
- **Khi so sánh,** case đang có điểm mà chuyển sang lỗi được tính là xấu đi. Điểm trung bình hai bên chỉ tính trên các case có điểm ở cả hai run, nên có thể khác điểm của từng run.
- **Với prompt,** câu trả lời bị cắt vì chạm giới hạn token, hoặc bị model từ chối, được ghi là lỗi thay vì chấm điểm.

## Cấu hình

Đặt qua biến môi trường, ví dụ trong mục `env` của `.mcp.json`:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `ASSAYER_PROJECT_ROOT` | Thư mục hiện tại | Dự án cần đánh giá. Đường dẫn tương đối tính từ đây |
| `ASSAYER_PROJECT_PYTHON` | Python trong `.venv` của dự án | Python dùng để chạy target `func:` |
| `ASSAYER_HOME` | `evals` | Nơi lưu kết quả (`runs/`) và báo cáo (`reports/`) |
| `ASSAYER_TIMEOUT` | `60` | Số giây tối đa cho mỗi case |
| `ASSAYER_MAX_TOKENS` | `16000` | Giới hạn token đầu ra mỗi case của target `prompt:` |
| `ASSAYER_PASS_THRESHOLD` | `1.0` | Điểm tối thiểu để tính là đạt, từ 0 đến 1 |
| `ASSAYER_LOG_LEVEL` | `INFO` | Mức log, ghi ra stderr |
| `ANTHROPIC_API_KEY` | | Cho target `prompt:`. Không cần nếu đã `ant auth login` |

## Lỗi thường gặp

| Thông báo | Cách xử lý |
|---|---|
| `No Python found at ...` | Tạo `.venv` trong dự án, hoặc đặt `ASSAYER_PROJECT_PYTHON` |
| `ModuleNotFoundError` ở mọi case | Cài thư viện còn thiếu vào môi trường của dự án, không phải của Assayer. Nếu thiếu chính module của bạn, kiểm tra `ASSAYER_PROJECT_ROOT` |
| `is not part of the project` | Target `func:` phải trỏ tới module trong dự án, không phải thư viện đã cài |
| `Timeout after 60s` ở case đầu | Thời gian import cũng được tính. Tăng `ASSAYER_TIMEOUT` |
| `401 invalid x-api-key` | Key sai hoặc đã bị xóa. Gói Claude Pro hoặc Max không kèm API key |
| `The dataset has ... cases` | Dataset trên 200 case cần `limit` để chạy thử, hoặc `confirm=true` để chạy hết |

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

Phát hành bản mới: đổi `version` trong `pyproject.toml`, chạy `uv lock`, cập nhật CHANGELOG và merge vào `main`. Sau đó `git pull` rồi gắn tag `vX.Y.Z` trên `main` và đẩy tag lên; workflow sẽ đưa bản đó lên PyPI.

## Lưu ý an toàn

- Target dạng `func:` sẽ import và chạy mã Python trong dự án của bạn. Mã chạy trong tiến trình con, nhưng **đó không phải sandbox**: nó có đầy đủ quyền của bạn, gồm đọc, ghi file và truy cập mạng. Chỉ dùng với mã bạn tin tưởng.
- File kết quả và báo cáo chứa nguyên văn prompt, input và output. Nếu chúng có dữ liệu nhạy cảm, hãy thêm `evals/` vào `.gitignore`.

## Giấy phép

[MIT](https://github.com/ferr2764/Assayer/blob/main/LICENSE)

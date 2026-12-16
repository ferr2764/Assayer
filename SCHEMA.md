# Định dạng kết quả

Phiên bản schema: `1.0`.

Mỗi run được ghi vào một file `runs/<run_id>.json`. Mọi trường dưới đây luôn có mặt trong file; trường ghi "hoặc `null`" có thể không có giá trị. Không đổi hay bỏ trường nào mà không tăng `schema_version`. Công cụ đọc file nên bỏ qua các trường lạ.

## Ví dụ

```json
{
  "schema_version": "1.0",
  "run_id": "2026-12-16T02-40-00_tra_loi_v2",
  "parent_run_id": null,
  "run_name": "tra_loi_v2",
  "created_at": "2026-12-16T02:40:00+07:00",
  "dataset": {
    "path": "evals/data/qa.jsonl",
    "sha256": "a1b2c3...",
    "num_cases": 50
  },
  "target": {
    "type": "prompt",
    "ref": "prompts/tra_loi.txt",
    "model": "claude-haiku-5-5",
    "template": "Trả lời ngắn gọn câu hỏi sau: {input}"
  },
  "scorers": ["contains", "json_valid"],
  "summary": {
    "num_cases": 50,
    "num_scored": 48,
    "num_errors": 2,
    "mean_score": 0.81,
    "pass_threshold": 1.0,
    "pass_rate": 0.75,
    "total_latency_ms": 42310,
    "total_tokens_in": 12034,
    "total_tokens_out": 8831
  },
  "by_tag": {
    "địa lý": {"num_cases": 10, "mean_score": 0.9},
    "định dạng": {"num_cases": 8, "mean_score": 0.62}
  },
  "cases": [
    {
      "id": "q001",
      "input": "Thủ đô của Việt Nam là gì?",
      "expected": "Hà Nội",
      "output": "Thủ đô của Việt Nam là Hà Nội.",
      "scores": [
        {"scorer": "contains", "score": 1.0, "reason": "chứa 'Hà Nội'"}
      ],
      "score": 1.0,
      "tags": ["địa lý"],
      "latency_ms": 812,
      "tokens_in": 24,
      "tokens_out": 11,
      "error": null,
      "meta": {}
    }
  ]
}
```

Xem thêm một file đầy đủ, có case lỗi và case không chấm được: [run_qa_sample.json](tests/fixtures/run_qa_sample.json).

## Các trường

### Cấp cao nhất

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `schema_version` | chuỗi | Luôn là `"1.0"` |
| `run_id` | chuỗi | Trùng tên file, bắt đầu bằng thời điểm chạy |
| `parent_run_id` | chuỗi hoặc `null` | Run gốc, nếu run này do `eval_score` tạo |
| `run_name` | chuỗi | Tên do người dùng đặt, hoặc lấy từ target |
| `created_at` | chuỗi | Thời điểm bắt đầu run |
| `dataset` | object | Dataset đã dùng |
| `target` | object | Thứ được đánh giá |
| `scorers` | mảng chuỗi | Scorer truyền vào khi chạy. Case có scorer riêng có thể dùng scorer khác |
| `summary` | object | Số liệu tổng hợp |
| `by_tag` | object | Khóa là tag, giá trị gồm `num_cases` và `mean_score` (số hoặc `null`) |
| `cases` | mảng object | Kết quả từng case, theo thứ tự trong dataset |

### `dataset`

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `path` | chuỗi | Tính từ thư mục dự án, hoặc đường dẫn tuyệt đối nếu nằm ngoài |
| `sha256` | chuỗi | Mã băm nội dung file |
| `num_cases` | số nguyên | Số case hợp lệ trong file. Có thể lớn hơn `summary.num_cases` khi dùng `limit` |

### `target`

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `type` | `"prompt"` hoặc `"func"` | Loại target |
| `ref` | chuỗi | Đường dẫn file prompt, hoặc `module.hàm` |
| `model` | chuỗi hoặc `null` | Model, chỉ có với `prompt` |
| `template` | chuỗi hoặc `null` | Nội dung file prompt, chỉ có với `prompt` |

### `summary`

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `num_cases` | số nguyên | Số case đã chạy |
| `num_scored` | số nguyên | Số case có điểm |
| `num_errors` | số nguyên | Số case lỗi |
| `mean_score` | số hoặc `null` | Điểm trung bình của các case có điểm |
| `pass_threshold` | số | Ngưỡng đạt, từ 0 đến 1 |
| `pass_rate` | số hoặc `null` | Tỉ lệ case đạt, từ 0 đến 1 |
| `total_latency_ms` | số nguyên | Tổng thời gian chạy các case |
| `total_tokens_in`, `total_tokens_out` | số nguyên hoặc `null` | Tổng token, `null` nếu target không báo |

### `cases[]`

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `id`, `input`, `expected`, `tags`, `meta` | | Chép từ dataset. `expected` là `null` nếu không có |
| `output` | chuỗi hoặc `null` | Output của target. Có thể có cả khi `error` khác `null`, nếu output chưa hoàn chỉnh |
| `scores` | mảng object | Mỗi phần tử gồm `scorer`, `score` (từ 0 đến 1, hoặc `null`) và `reason`. Rỗng nếu case lỗi |
| `score` | số hoặc `null` | Trung bình các `score` khác `null` |
| `latency_ms` | số nguyên | Thời gian chạy case |
| `tokens_in`, `tokens_out` | số nguyên hoặc `null` | Số token |
| `error` | chuỗi hoặc `null` | Thông báo lỗi |

`output` và `error` dài quá 100 KB bị cắt, và kết thúc bằng `…[truncated by assayer]`.

## Quy tắc

- `schema_version` bắt buộc. Dashboard kiểm tra trường này trước khi đọc.
- `score` của case là `null` nếu không có scorer nào áp dụng được.
- `parent_run_id` là `run_id` của run gốc nếu run được tạo bởi `eval_score`, `null` nếu là run từ `eval_run`. Run gốc không bị thay đổi.
- `target.template` là nguyên văn file prompt lúc chạy, `null` với target `func:`. Nhờ vậy vẫn biết run dùng bản prompt nào khi file đã sửa.
- `pass_threshold` là ngưỡng đạt đã dùng cho run, lấy từ `ASSAYER_PASS_THRESHOLD`.
- `pass_rate` là tỉ lệ case có `score >= pass_threshold`, tính trên `num_scored` (các case có `score` khác `null`).
- `error` là chuỗi nếu case lỗi, `null` nếu không.
- Thời gian dùng ISO 8601 kèm múi giờ.
- Ghi file bằng cách ghi ra file tạm rồi đổi tên, để không để lại file hỏng khi bị dừng giữa chừng.

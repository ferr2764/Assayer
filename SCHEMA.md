# Định dạng kết quả

Phiên bản schema: `1.0` (bản nháp, có thể thay đổi trước bản `v0.1.0`).

Mỗi run được ghi vào một file `runs/<run_id>.json`. Sau khi phát hành, các trường bắt buộc không thay đổi nếu không tăng `schema_version`.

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

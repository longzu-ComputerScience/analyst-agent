## Tóm tắt
<!-- Mô tả ngắn gọn mục tiêu của PR, use case liên quan (ví dụ UC-01, UC-06...) và link issue nếu có -->

- ...
- ...

## Phạm vi thay đổi
- [ ] `backend/`
- [ ] `db-tools/`
- [ ] `frontend/`
- [ ] `policies/` hoặc `skills/`
- [ ] `evals/` hoặc `tests/`
- [ ] `docs/`

## Cách kiểm thử
<!-- Ghi rõ các lệnh test/eval đã chạy và kết quả -->

```powershell
# Kiểm tra an toàn & checklist repo
.\_local\venv\Scripts\python.exe scripts/check_project.py .

# Backend tests
$env:PYTHONPATH="backend/src;db-tools/src;."
.\_local\venv\Scripts\python.exe -m pytest -q backend/tests/

# Frontend checks (nếu có thay đổi frontend/)
npm.cmd --prefix frontend run test
npm.cmd --prefix frontend run build
```

## Checklist trước khi merge
- [ ] Không commit `.env`, API key, mật khẩu, DSN thật hoặc dữ liệu PII vào Git/log/trace
- [ ] `scripts/check_project.py .` đạt 0 `FAIL`
- [ ] Các unit test / integration test liên quan đã được thêm/cập nhật và pass
- [ ] Frontend typecheck / test / build đã pass (nếu sửa `frontend/`)
- [ ] Hợp đồng API (`frontend/src/api/contracts.ts` ↔ `backend/src/analytics_backend/schemas/`) đồng bộ
- [ ] SQL read-only, RBAC/masking và output PII scanner được giữ nguyên (nếu liên quan)
- [ ] Đã chạy lại eval liên quan và ghi nhận kết quả (nếu ảnh hưởng hành vi agent/retrieval/reviewer)

## Bằng chứng kiểm thử (Evidence)
<!-- Dán tóm tắt kết quả test, số liệu eval hoặc ảnh chụp giao diện (không chứa PII/secret) -->

- ...

## Rủi ro và phương án Rollback
- **Rủi ro:** <!-- Nêu các rủi ro hoặc ảnh hưởng có thể xảy ra -->
- **Rollback:** <!-- Cách hoàn tác an toàn nếu phát sinh sự cố -->

## Người review
<!-- @mention thành viên phụ trách review -->

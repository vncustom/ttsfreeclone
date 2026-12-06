# TTS Local

App chuyển văn bản thành giọng nói chạy trên máy, giao diện theo ttsforfree.com. Không đăng nhập, không credit, không quảng cáo. Kế hoạch chi tiết: [PLAN.md](PLAN.md).

## Cài lần đầu
```powershell
cd backend; python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt; cd ..
cd frontend; npm install; cd ..
```
Tuỳ chọn: copy `backend/.env.example` thành `backend/.env` và điền `GEMINI_API_KEY` để có giọng Gemini.

## Chạy
```powershell
.\start.ps1
```
Mở http://localhost:5173

Hoặc chạy một cổng duy nhất: `cd frontend; npm run build`, rồi chạy backend và mở http://localhost:8000

Audio lưu ở `backend/data/audio`, lịch sử ở `backend/data/app.db`.

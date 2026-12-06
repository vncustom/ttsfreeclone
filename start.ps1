# Chạy app: backend (cổng 8000) + frontend dev (cổng 5173)
# Mở http://localhost:5173 sau khi chạy
$root = $PSScriptRoot
Start-Process powershell -ArgumentList '-NoExit', '-Command', "cd '$root\backend'; .\.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload"
Start-Process powershell -ArgumentList '-NoExit', '-Command', "cd '$root\frontend'; npm run dev"

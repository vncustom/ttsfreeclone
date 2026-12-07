# TTS Local

App chuyển văn bản thành giọng nói chạy trên máy, giao diện theo ttsforfree.com. Không đăng nhập, không credit, không quảng cáo. Kế hoạch chi tiết: [PLAN.md](PLAN.md).

## Cài lần đầu
```powershell
cd backend; python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt; cd ..
cd frontend; npm install; cd ..
winget install Gyan.FFmpeg   # cần cho Video → SRT và dựng video sau này
```
Nếu ffmpeg nằm chỗ khác, đặt `FFMPEG_PATH=` (đường dẫn tới ffmpeg.exe hoặc thư mục bin) trong `backend/.env`.
Lồng tiếng từ link YouTube cần Node.js (đã có sẵn vì dùng để build giao diện). yt-dlp được cài cùng thư viện Python; nếu link YouTube báo lỗi, cập nhật bằng `backend\.venv\Scripts\python -m pip install -U "yt-dlp[default]"`.
Nhập file PowerPoint ở trang Ảnh → Video cần Microsoft PowerPoint hoặc LibreOffice. PDF không cần gì thêm.
Tuỳ chọn: copy `backend/.env.example` thành `backend/.env` và điền `GEMINI_API_KEY` để có giọng Gemini.

Cùng key đó dùng cho nghe chép, dịch và rút gọn phụ đề.
- `GEMINI_TEXT_MODEL` trong `.env` chọn model thử đầu tiên khi nghe chép audio.
- Dịch và rút gọn luôn đi theo thứ tự `gemini-flash-lite-latest` → `gemini-flash-latest` → `gemma-4-31b-it` → `gemini-3.6-flash` → `gemini-3.8-flash`.
- Model quá tải hoặc hết lượt thì app tự chuyển model kế. Kết quả ghi rõ model nào đã trả lời. Chi tiết ở PLAN.md, mục "Model dự phòng".

## Chạy
**Cách nhanh nhất:** double-click `run.bat`.
- Lần đầu: tự tạo môi trường Python, cài thư viện và build giao diện.
- Mỗi lần mở: tự build lại khi mã nguồn đổi, rồi mở http://127.0.0.1:8000.
- Đóng cửa sổ đen là tắt app. Nếu app đang chạy sẵn, `run.bat` chỉ mở trình duyệt.

Chế độ phát triển (tự nạp lại khi sửa code): `.\start.ps1`, rồi mở http://localhost:5173

Audio lưu ở `backend/data/audio`, lịch sử ở `backend/data/app.db`.

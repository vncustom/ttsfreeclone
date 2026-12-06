# TTS Local – kế hoạch dựng app (clone chức năng ttsforfree.com/vi, chạy local)

## 1. Kết quả nghiên cứu web gốc

**Bố cục**
- Sidebar trái (tối): logo, ô "Tìm công cụ…", nhóm menu: Sáng tạo Video · Chuyển văn bản · Claude & ChatGPT · Công cụ miễn phí · Tài nguyên & API, nút chế độ tối.
- Topbar: lời chào, trợ giúp, chọn ngôn ngữ giao diện, thông báo, đăng nhập.
- Trang chính "Chuyển văn bản (TTS)":
  - Cột trái: chọn chế độ **Văn bản đơn** / **Nhiều đoạn** (mỗi đoạn ra 1 file audio riêng), ô nhập văn bản, bộ đếm ký tự, nút Xoá.
  - Cột phải: tab **Giọng đọc** / **Lịch sử**.
    - Giọng đọc: chọn ngôn ngữ (+ nút "Nhận diện" tự phát hiện ngôn ngữ), tab Tất cả / Gần đây / Yêu thích / Của tôi, lọc nhà cung cấp (Google, OpenAI, Azure, Gemini), ô tìm giọng, danh sách thẻ giọng (tên, đánh giá sao, mô tả "Miền Bắc, chuẩn", nút Nghe thử).
    - Cấu hình: Cao độ, Tốc độ (1.0x), Âm lượng (100%); nút Nghe thử, Tạo audio.
    - Lịch sử: lọc khoảng thời gian (hôm nay, 7 ngày, 30 ngày, tuỳ chỉnh…), phân trang.
- Các công cụ khác: TTS đa giọng đọc, Thiết kế giọng (Voice Design), Remix giọng, Tài liệu → Giọng nói, TTS Forge SSML, SRT → Speech, Video → SRT, Dịch SRT, Lồng tiếng video.

**Kỹ thuật**
- Frontend Next.js; backend riêng ở `/be/api/...` (`common/getListVoice`, `common/getListLanguage`, `tts/create` → trả URL file MP3 trên CDN). Request có chữ ký, không dùng lại được → app local sẽ **gọi thẳng nhà cung cấp giọng**.
- Nguồn giọng: Google Cloud TTS (Standard/WaveNet/Neural2/Chirp3-HD), Microsoft Azure Neural (HoaiMy, NamMinh), OpenAI TTS (Echo, Onyx, Coral…), Google Gemini TTS (Puck, Kore, Charon… + giọng "persona" Việt như Ngọc Anh, Minh Khang = giọng Gemini + prompt phong cách).

**Bỏ đi trong bản local**: đăng nhập, credit, quảng cáo, nâng cấp Pro, affiliate, thông báo.

## 2. Nguồn giọng cho bản local

| Nhà cung cấp | Cách dùng | Chi phí | Ghi chú |
|---|---|---|---|
| **Microsoft Edge Neural** (thư viện `edge-tts`) | không cần key | miễn phí | Cùng giọng Azure Neural (vi-VN-HoaiMy, vi-VN-NamMinh) + ~400 giọng 140 ngôn ngữ. Mặc định. |
| **Google Gemini TTS** | `GEMINI_API_KEY` (Google AI Studio) | có free tier | 30 giọng đa ngôn ngữ, nhận prompt phong cách → làm được giọng persona, đa giọng, Voice Design. |
| Google Cloud TTS | API key Google Cloud | free 1–4 triệu ký tự/tháng | Tuỳ chọn, giai đoạn sau. |
| OpenAI TTS | `OPENAI_API_KEY` | trả phí | Tuỳ chọn, giai đoạn sau. |

## 3. Kiến trúc

```
ttsfreeclone/
  backend/   Python 3.13 + FastAPI
    app.py          API + phục vụ file audio + phục vụ frontend đã build
    providers/      edge.py, gemini.py (sau: google_cloud.py, openai.py)
    data/           audio/*.mp3|wav, app.db (SQLite: lịch sử, yêu thích)
  frontend/  React + Vite (CSS tự viết theo bố cục web gốc, có dark mode)
  start.ps1  chạy cả hai
```

API nội bộ: `GET /api/languages`, `GET /api/voices?lang=`, `POST /api/tts`, `GET /api/history`, `DELETE /api/history/{id}`, `GET /api/favorites`, `POST /api/favorites`.

## 4. Lộ trình

- ✅ **Giai đoạn 1 – TTS cơ bản**: giao diện sidebar + trang TTS, văn bản đơn / nhiều đoạn, chọn ngôn ngữ, lọc nhà cung cấp, tìm giọng, nghe thử, tốc độ/cao độ/âm lượng, tạo audio, nghe/tải về, lịch sử (SQLite), dark mode. Edge + Gemini (30 giọng + 10 persona Việt, chọn model).
- ✅ **Giai đoạn 2**: yêu thích, giọng gần đây, nhận diện ngôn ngữ (langdetect), Gemini xuất MP3 (lameenc, không cần ffmpeg) + tự chia/ghép văn bản dài + cắt nhiễu cuối, tải ZIP / ghép 1 file cho chế độ nhiều đoạn, Ctrl+Enter để tạo.
- ✅ **Giai đoạn 3 – công cụ**: TTS đa giọng (thư viện người nói, block, nhập nhanh `Tên: nội dung`), Tài liệu → Giọng nói (PDF/DOCX/TXT/MD), SRT → Speech (người nói `[A]`, khớp timeline, tự tăng tốc), TTS Forge SSML (break, prosody, emphasis, say-as, sub, voice, p/s — tự diễn giải vì Edge không nhận SSML tuỳ biến). Việc dài chạy nền có thanh tiến độ (`/api/jobs/{id}`).
- ✅ **Giai đoạn 4 – Gemini nâng cao**:
  - Thiết kế giọng: mô tả bằng lời → Gemini Voices API (`POST /v1beta/voices`) tạo giọng lưu trữ `voice_…` kèm audio mẫu, dùng được ở mọi công cụ (chỉ model 3.8). Hết hạn sau 1 năm không dùng, tối đa 200 giọng.
  - Remix giọng: thử remix qua API (cần Paid Tier 1). Nếu ở free tier thì tự chuyển sang "giọng phong cách" (giọng gốc + mô tả thay đổi).
  - Tab "⭐ Của tôi": đổi tên, xoá (xoá cả trên Gemini), nghe thử.
  - Google Cloud TTS / OpenAI TTS: tự bật khi có `GOOGLE_TTS_API_KEY` / `OPENAI_API_KEY` trong `.env` (chưa test vì chưa có key).
- Tuỳ chọn: Video → SRT (Whisper local), dịch SRT, lồng tiếng video.

## 5. Cần từ bạn
- Không cần đăng nhập web gốc cho giai đoạn 1.
- Muốn có giọng Gemini: tạo key miễn phí tại https://aistudio.google.com/apikey rồi điền vào `backend/.env`.
- ffmpeg (giai đoạn 2): `winget install Gyan.FFmpeg`.

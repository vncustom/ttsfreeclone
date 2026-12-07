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
- ✅ **Giai đoạn 5 – Phụ đề**:
  - ffmpeg (Gyan.FFmpeg qua winget, `backend/media.py`) tách âm thanh từ mọi định dạng video/audio. Dùng lại cho phần dựng video sau này.
  - Video → SRT: cắt thành đoạn ~5 phút ở chỗ lặng, Gemini (model văn bản, xem mục "Model dự phòng") trả về cue JSON kèm mốc thời gian, có tuỳ chọn phân biệt người nói [A]/[B].
  - Dịch SRT: Gemini dịch theo lô 80 block, giữ nguyên id và mốc thời gian.
  - Video → SRT có công tắc "Dịch phụ đề" để dịch luôn sau khi nhận dạng. Kết quả có 2 tab: bản gốc và bản dịch.
  - Mọi kết quả SRT tải được thêm bản .txt (chỉ lời thoại, không số thứ tự, không mốc thời gian).
  - Chuyển tiếp 1 chạm: Video → SRT → Dịch → SRT → Giọng nói.
- ✅ **Lồng tiếng video**: bước 5 ở trang SRT → Giọng nói (`backend/video.py`).
  - ffmpeg trộn giọng mới với tiếng gốc (mức tuỳ chỉnh), giữ nguyên độ dài video.
  - Phụ đề: không kèm, bật/tắt được (mov_text, copy hình) hoặc in cứng (libx264). Nếu codec hình không vào được MP4 thì tự mã hoá lại.
  - Video chọn ở Video → SRT được chuyển thẳng qua các bước.
- ✅ `run.bat`: double-click để cài (lần đầu), build và chạy.
- ✅ **Ảnh → Video** (`backend/slideshow.py`, trang `#slides`):
  - Mỗi cảnh gồm ảnh và lời đọc. Có thể dán kịch bản, mỗi đoạn là một cảnh.
  - Khổ 16:9 / 9:16 / 1:1. Ảnh lệch khung: nền mờ / cắt cho đầy / viền đen.
  - Zoom Ken Burns (xen kẽ vào/ra), chuyển cảnh xfade, nhạc nền tự lặp và nhỏ dần ở cuối.
  - Phụ đề in lên hình, khớp từng câu:
    - Edge/Azure: tạo giọng từng câu nên mốc thời gian chính xác.
    - Gemini: gửi nhiều câu trong một request rồi cắt audio ở khoảng nghỉ giữa các câu, nên phụ đề cũng khớp từng câu.
  - Kiểu chữ phụ đề: độ dày viền, màu chữ/viền, đổ bóng, hộp nền, chữ đậm, vị trí; có mẫu nhanh và xem trước.
  - Xuất MP4 + SRT + MP3 giọng đọc.
- ✅ **Tiết kiệm quota Gemini**:
  - SRT → Speech và Ảnh → Video gửi tối đa 1500 ký tự / 40 dòng mỗi request, cắt audio tại các khoảng lặng (`audio.split_at_pauses`). Block dài hơn chỗ trống được tăng tốc bằng ffmpeg atempo, không tốn thêm request.
  - Lời dặn phong cách viết bằng tiếng Anh, tách rõ khỏi lời đọc. Nếu audio dài bất thường (nghi đọc lẫn lời dặn) thì tự thử lại 1 lần.
- ✅ **Nhập PDF / PowerPoint** (`backend/slide_import.py`): mỗi trang/slide thành một cảnh.
  - PDF dựng ảnh bằng PyMuPDF.
  - PPTX/PPT xuất bằng chính PowerPoint (giữ đúng font, bỏ slide ẩn). Không có PowerPoint thì dùng LibreOffice.
  - Lời đọc lấy từ ghi chú diễn giả, chữ trên slide, hoặc để trống.
- ✅ **Nhiều giọng trong một video**: thêm giọng phụ, mỗi cảnh chọn giọng. Trong kịch bản viết `Tên giọng: lời` để gán giọng. Câu Gemini cùng giọng vẫn gộp request.
- ✅ **Lồng tiếng 1 chạm** (`backend/dubbing.py`, trang `#dubbing`):
  - Đầu vào: link (YouTube, Facebook, TikTok… qua yt-dlp, YouTube dùng Node làm JS runtime) hoặc file MP4/MKV/MOV/MXF….
  - Ngôn ngữ gốc tự nhận diện hoặc chọn tay. Dịch và rút gọn theo chuỗi model dịch (xem mục "Model dự phòng").
  - Soát sửa: câu dịch cần tăng tốc quá 15 % thì Gemini rút gọn rồi đọc lại; phần còn dư được tăng tốc.
  - Kết quả: MP4 (phụ đề kèm hoặc in cứng), SRT đích + SRT gốc, MP3 giọng. Trình phát bật/tắt phụ đề, có nút mở thư mục.
- ✅ **Quản lý file** (`backend/files.py`, trang `#files`, menu Tài nguyên):
  - Gom file theo lần tạo (batch), phân loại Lồng tiếng / Ảnh → Video / Giọng nói / Nghe thử. Có tìm kiếm, xem/nghe, tải, mở thư mục.
  - Xoá từng mục hoặc nhiều mục; dọn file cũ hơn N ngày. Xoá file thì xoá luôn dòng lịch sử đi kèm.
  - Mẫu giọng để riêng ở `data/samples` (`backend/samples.py`):
    - Nghe thử giọng: mỗi giọng (kèm cài đặt) tạo câu mẫu một lần, sau đó phát lại file có sẵn.
    - Mẫu của "Giọng của tôi" ở `data/samples/my`.
    - Nghe thử đoạn văn tự gõ ghi vào `data/tmp`, tự xoá sau 1 giờ.
    - `data/audio` chỉ còn file kết quả thật.
  - Trang Lồng tiếng có nút Ẩn / 🗑 Xoá, và tự bỏ thẻ của video đã bị xoá.
- Edge TTS: tự thử lại 6 lần, giãn dần thời gian chờ, khi máy chủ Edge ngắt kết nối tạm thời.
- ✅ **Model dự phòng (fallback)**: mọi tác vụ văn bản đi qua `subtitles.gemini_json`.
  - Các chuỗi model:

    | Tác vụ | Thứ tự thử |
    |---|---|
    | Nghe chép audio (Video → SRT, bước nhận dạng của Lồng tiếng) | `GEMINI_TEXT_MODEL` trong `.env` → `gemini-3.8-flash` → `gemini-3.6-flash` → `gemini-flash-latest` → `gemini-flash-lite-latest` |
    | Dịch (Dịch SRT, Video → SRT có bật dịch, Lồng tiếng) và rút gọn câu (Lồng tiếng) | `gemini-flash-lite-latest` → `gemini-flash-latest` → `gemma-4-31b-it` → `gemini-3.6-flash` → `gemini-3.8-flash` (`TRANSLATE_MODELS`) |

  - Gemma chỉ dùng cho tác vụ chữ: có hạn mức free riêng, nhưng chậm hơn (~30 s/lô) và đôi khi cũng báo 503.
  - Xử lý lỗi trên mỗi model:
    - 503/500: thử lại 3 lần (chờ 3/6/9 s) rồi chuyển model kế.
    - 429 theo phút: chờ đúng `retryDelay` rồi thử lại cùng model.
    - 429 theo ngày: bỏ qua model đó ít nhất 1 giờ.
    - 404 hoặc "not supported": chuyển model kế.
    - Lỗi mạng: thử lại.
  - Kết quả hiện dòng 🤖 cho biết model nào đã trả lời (kèm số lô). Model tô vàng là model dự phòng.
  - Gemini TTS: `3.8-flash-tts` → `3.8-flash-lite-tts` → `2.5-flash-preview-tts`, chỉ chuyển khi hết quota ngày. 503 thì thử lại 4 lần trên cùng model.
  - Thiết kế / Remix giọng: không có dự phòng.
- Gợi ý tiếp: nhạc nền riêng cho từng đoạn, logo/watermark, xuất nhiều khổ cùng lúc. Google Cloud / OpenAI TTS chưa test (cần key).

## 5. Cần từ bạn
- Không cần đăng nhập web gốc cho giai đoạn 1.
- Muốn có giọng Gemini: tạo key miễn phí tại https://aistudio.google.com/apikey rồi điền vào `backend/.env`.
- ffmpeg (giai đoạn 2): `winget install Gyan.FFmpeg`.

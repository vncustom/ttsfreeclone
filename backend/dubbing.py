"""One-click video dubbing: link or file -> transcribe -> translate -> new voice -> dubbed MP4.

Steps:
  1. get the video (upload, or a YouTube / Facebook / TikTok… link through yt-dlp)
  2. Gemini transcribes the speech with timings (source language given or auto-detected)
  3. Gemini (flash-lite by default) translates the lines
  4. TTS speaks each line (Gemini voices: many lines per request)
  5. lines far too long for their slot are shortened by Gemini and spoken again ("soát sửa")
  6. ffmpeg mixes the new voice over the quieter original sound, adds subtitles
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from langdetect import DetectorFactory, LangDetectException, detect
from pydantic import BaseModel, ValidationError

import audio
import files
import jobs
import media
import store
from engine import VoiceCfg, synth_many
from subtitles import (TRANSLATE_MODELS, gemini_json, load_audio, model_list, to_srt, transcribe_pcm,
                       translate_cues)
from tools import place_on_timeline, rooms_for
from video import ISO3, audio_path, build_args

router = APIRouter(prefix="/api")
DetectorFactory.seed = 0

MAX_UPLOAD = 4 * 1024 * 1024 * 1024
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".mxf", ".avi", ".webm", ".m4v", ".ts", ".mts", ".flv", ".wmv"}
SHORTEN_OVER = 1.15      # a line needing more than 15 % speed-up gets rewritten shorter


# ---------------------------------------------------------------- download
def download(url: str, out_dir: Path, job: jobs.Job) -> tuple[Path, str]:
    """yt-dlp: best video up to 1080p + best audio, merged to MP4. Returns (file, title)."""
    import yt_dlp

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            got = d.get("downloaded_bytes") or 0
            job.message = (f"Đang tải video… {got * 100 // total}% ({got / 1048576:.0f}/{total / 1048576:.0f} MB)"
                           if total else f"Đang tải video… {got / 1048576:.0f} MB")
        elif d.get("status") == "finished":
            job.message = "Đang ghép hình và tiếng của video tải về…"

    opts = {
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "source.%(ext)s"),
        "ffmpeg_location": media.require(),
        "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
        "progress_hooks": [hook],
        "js_runtimes": {"deno": {}, "node": {}},   # YouTube needs a JS runtime; Node comes with the app's build tools
        "restrictfilenames": True,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=True)
    except Exception as e:  # noqa: BLE001
        msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "")
        raise RuntimeError(f"Không tải được video từ link: {msg[:300]}") from e
    files = [p for p in out_dir.glob("source.*") if p.suffix not in (".part", ".ytdl")]
    if not files:
        raise RuntimeError("yt-dlp không tạo ra file video")
    return max(files, key=lambda p: p.stat().st_size), str(info.get("title") or "video")


# ---------------------------------------------------------------- shorten long lines
SHORT_SCHEMA = {
    "type": "ARRAY",
    "items": {"type": "OBJECT", "properties": {"id": {"type": "INTEGER"}, "text": {"type": "STRING"}},
              "required": ["id", "text"]},
}


async def shorten(lines: list[dict], target: str, job: jobs.Job, used: list) -> dict[int, str]:
    """lines: [{id, text, max_chars}] -> {id: shorter text}. One Gemini request."""
    prompt = (
        f"These dubbing lines in language '{target}' are too long to be spoken in the time available.\n"
        "Rewrite each one shorter so it fits within max_chars characters, keeping the meaning, tone and "
        "key facts. Use natural spoken wording; drop filler words first. Return one item per id.\n"
        "Input JSON:\n" + json.dumps(lines, ensure_ascii=False)
    )
    items = await gemini_json([{"text": prompt}], SHORT_SCHEMA, job, used=used, chain=TRANSLATE_MODELS)
    return {int(it["id"]): str(it.get("text", "")).strip() for it in items if isinstance(it, dict) and it.get("text")}


# ---------------------------------------------------------------- endpoint
class Options(BaseModel):
    src_lang: str = ""            # "" = detect
    target: str = "vi"
    orig_volume: float = 0.15     # 0..1 level of the original soundtrack under the new voice
    subs: str = "soft"            # none | soft | burn
    shorten: bool = True
    notes: str = ""               # extra translation instructions


def to_vtt(cues: list[dict]) -> str:
    def t(x: float) -> str:
        ms = int(round(max(0.0, x) * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"
    return "WEBVTT\n\n" + "\n".join(f"{t(c['start'])} --> {t(c['end'])}\n{c['text']}\n" for c in cues)


@router.post("/dubbing")
async def dubbing(
    file: UploadFile | None = File(default=None),
    url: str = Form(""),
    voice: str = Form(...),
    options: str = Form("{}"),
):
    try:
        v = VoiceCfg(**json.loads(voice))
        opt = Options(**json.loads(options))
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, f"Dữ liệu không hợp lệ: {e}")
    if opt.subs not in ("none", "soft", "burn"):
        raise HTTPException(400, "subs phải là none | soft | burn")
    url = url.strip()
    has_file = file is not None and bool(file.filename)
    if not has_file and not url:
        raise HTTPException(400, "Hãy dán link video hoặc chọn file")
    if url and not has_file and not re.match(r"^https?://", url, re.I):
        raise HTTPException(400, "Link phải bắt đầu bằng http:// hoặc https://")

    work = Path(tempfile.mkdtemp(prefix="dubbing_"))
    title = ""
    src: Path | None = None
    if has_file:
        ext = Path(file.filename).suffix.lower()
        if ext not in VIDEO_EXT:
            shutil.rmtree(work, ignore_errors=True)
            raise HTTPException(400, f"Định dạng {ext or '?'} chưa hỗ trợ. Dùng MP4, MKV, MOV, MXF…")
        src = work / f"source{ext}"
        size = 0
        with open(src, "wb") as fh:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    fh.close()
                    shutil.rmtree(work, ignore_errors=True)
                    raise HTTPException(413, "Video quá lớn (tối đa 4 GB)")
                fh.write(chunk)
        title = Path(file.filename).stem

    async def run(job: jobs.Job):
        nonlocal src, title
        t0 = time.time()
        stt_used: list[str] = []
        tr_used: list[str] = []
        short_used: list[str] = []
        try:
            # 1. video
            if src is None:
                job.message = "Đang tải video từ link…"
                src, title = await asyncio.to_thread(download, url, work, job)
            info = await asyncio.to_thread(media.probe, str(src))
            if not info["has_video"]:
                raise RuntimeError("File không có hình")
            if not info["has_audio"]:
                raise RuntimeError("Video không có tiếng để lồng")
            job.step()

            # 2. transcribe
            job.message = "Đang tách âm thanh…"
            a = await asyncio.to_thread(load_audio, str(src))
            cues = await transcribe_pcm(a, opt.src_lang, False, None, "Đang nhận dạng lời nói", stt_used)
            if not cues:
                raise RuntimeError("Không nghe thấy lời nói nào trong video")
            src_lang = opt.src_lang
            if not src_lang:
                try:
                    src_lang = detect(" ".join(c["text"] for c in cues)[:3000]).split("-")[0]
                except LangDetectException:
                    src_lang = ""
            job.step()

            # 3. translate
            same = src_lang and src_lang.split("-")[0] == opt.target.split("-")[0]
            if same:
                tr = [dict(c) for c in cues]
            else:
                job.message = f"Đang dịch {len(cues)} câu…"
                job.total += (len(cues) + 79) // 80     # translate_cues steps once per batch
                tr = await translate_cues(cues, opt.target, opt.notes, job, source=src_lang, used=tr_used)
            job.step()

            # 4. voice
            job.message = f"Đang tạo giọng cho {len(tr)} câu…"
            texts = [c["text"] for c in tr]
            starts = [c["start"] for c in tr]
            ends = [c["end"] for c in tr]
            voices = [v] * len(tr)
            pcms = await synth_many(list(zip(voices, texts)))

            # 5. rewrite lines that would need a big speed-up
            revised = 0
            if opt.shorten:
                rooms = rooms_for(starts, ends)
                long_ = [i for i, p in enumerate(pcms) if audio.seconds(p) > rooms[i] * SHORTEN_OVER + 0.1]
                if long_:
                    job.message = f"Đang soát sửa {len(long_)} câu quá dài so với thời lượng…"
                    req = [{"id": i, "text": texts[i],
                            "max_chars": max(8, int(len(texts[i]) * rooms[i] / audio.seconds(pcms[i]) * 0.95))}
                           for i in long_]
                    try:
                        short = await shorten(req, opt.target, job, short_used)
                    except RuntimeError:
                        short = {}   # keep the long lines; they are sped up below
                    redo = [i for i in long_ if short.get(i) and short[i] != texts[i]]
                    if redo:
                        job.message = f"Đang đọc lại {len(redo)} câu đã rút gọn…"
                        for i in redo:
                            texts[i] = short[i]
                            tr[i]["text"] = short[i]
                        for i, p in zip(redo, await synth_many([(v, texts[i]) for i in redo])):
                            pcms[i] = p
                        revised = len(redo)
            track, sped, late = await place_on_timeline(starts, ends, voices, texts, pcms, True, 1.6)
            (work / "voice.mp3").write_bytes(audio.to_mp3(track, 128))
            job.step()

            # 6. mix
            (work / "subs.srt").write_text(to_srt(tr), encoding="utf-8")
            args = build_args(src.name, "voice.mp3", info, max(0.0, min(opt.orig_volume, 1.0)), 1.0,
                              opt.subs, "subs.srt" if opt.subs != "none" else None, opt.target)
            job.message = "Đang ghép tiếng vào video" + (" và in phụ đề (mã hoá lại hình)…" if opt.subs == "burn" else "…")
            base = job.done

            def prog(f: float):
                job.done = base + int(f * 20)
            try:
                await asyncio.to_thread(media.run, args, info["duration"], prog, str(work))
            except RuntimeError:
                if opt.subs == "burn":
                    raise
                job.message = "Định dạng hình không hợp MP4, đang mã hoá lại…"
                i = args.index("copy")
                args[i - 1:i + 1] = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
                await asyncio.to_thread(media.run, args, info["duration"], prog, str(work))

            # save
            batch = store.new_batch()
            day = store.datetime.now().strftime("%Y%m%d")
            (store.AUDIO / day).mkdir(exist_ok=True)
            stem = f"{day}/{batch}_001_dub"
            shutil.move(str(work / "out.mp4"), store.AUDIO / f"{stem}.mp4")
            (store.AUDIO / f"{stem}.srt").write_text(to_srt(tr), encoding="utf-8")
            (store.AUDIO / f"{stem}.vtt").write_text(to_vtt(tr), encoding="utf-8")
            (store.AUDIO / f"{stem}_goc.srt").write_text(to_srt(cues), encoding="utf-8")
            shutil.move(str(work / "voice.mp3"), store.AUDIO / f"{stem}_voice.mp3")
            files.write_meta(stem, {"title": title, "target": opt.target, "src_lang": src_lang})
            job.done = job.total
            return {
                "title": title, "url": f"/audio/{stem}.mp4", "srt_url": f"/audio/{stem}.srt",
                "vtt_url": f"/audio/{stem}.vtt", "orig_srt_url": f"/audio/{stem}_goc.srt",
                "voice_url": f"/audio/{stem}_voice.mp3",
                "src_lang": src_lang, "target": opt.target, "same_lang": bool(same),
                "lines": len(tr), "revised": revised, "sped_up": sped, "late": late,
                "voice_name": v.voice_name or v.voice_id, "text_model": tr_used[0] if tr_used else "",
                "models": {"transcribe": model_list(stt_used), "translate": model_list(tr_used),
                           "shorten": model_list(short_used)},
                "elapsed": round(time.time() - t0, 1), "duration": round(info["duration"], 2),
                "size": (store.AUDIO / f"{stem}.mp4").stat().st_size,
                "cues": [{"start": c["start"], "end": c["end"], "text": c["text"]} for c in tr],
            }
        finally:
            shutil.rmtree(work, ignore_errors=True)

    job = jobs.start("dubbing", run, total=25)
    return {"job_id": job.id}


class RevealIn(BaseModel):
    url: str


@router.post("/reveal")
def reveal(p: RevealIn):
    """Open the file's folder in Explorer with the file selected (local app only)."""
    path = audio_path(p.url)
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])
    return {"ok": True}

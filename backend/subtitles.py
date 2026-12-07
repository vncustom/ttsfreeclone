"""Phase 5: Video/audio → SRT (Gemini speech recognition) and SRT translation (Gemini text).

Audio is decoded locally with ffmpeg, cut into ~5-minute chunks at quiet
points, encoded to small MP3s and sent inline to a Gemini text model that returns JSON cues.
"""
import asyncio
import base64
import json
import os
import re
import tempfile
from pathlib import Path

import httpx
import lameenc
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

import jobs
import media
from tools import parse_srt

router = APIRouter(prefix="/api")

RATE = 16000
CHUNK_SEC = 300
MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GB
# Transcription (audio in): Gemini only, GEMINI_TEXT_MODEL (.env) first, then this order.
TEXT_MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-flash-latest", "gemini-flash-lite-latest"]
# Text-only jobs (translate SRT, dubbing translate / shorten): fixed order, Gemma has its own free quota.
TRANSLATE_MODELS = ["gemini-flash-lite-latest", "gemini-flash-latest", "gemma-4-31b-it",
                    "gemini-3.6-flash", "gemini-3.8-flash"]
_exhausted: dict[str, float] = {}


# ---------------------------------------------------------------- helpers
def fmt_time(t: float) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(cues: list[dict]) -> str:
    out = []
    for i, c in enumerate(cues, 1):
        text = (f"[{c['speaker']}] " if c.get("speaker") else "") + c["text"]
        out.append(f"{i}\n{fmt_time(c['start'])} --> {fmt_time(c['end'])}\n{text}\n")
    return "\n".join(out)


def parse_ts(v) -> float:
    """Accept 12.5, "12.5", "01:02.300", "00:01:02,300"."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    parts = s.split(":")
    try:
        sec = 0.0
        for p in parts:
            sec = sec * 60 + float(p)
        return sec
    except ValueError:
        return 0.0


def load_audio(path: str) -> np.ndarray:
    """Decode any audio/video file to mono int16 at 16 kHz (ffmpeg)."""
    return media.decode_audio(path, RATE)


def split_points(a: np.ndarray) -> list[tuple[int, int]]:
    """~CHUNK_SEC pieces, each cut at the quietest 50 ms frame in the last 20 s before the target."""
    n, step, frame = len(a), CHUNK_SEC * RATE, RATE // 20
    spans, pos = [], 0
    while n - pos > step + 30 * RATE:
        lo, hi = pos + step - 20 * RATE, pos + step
        seg = a[lo:hi].astype(np.float32)
        frames = seg[: len(seg) // frame * frame].reshape(-1, frame)
        cut = lo + int(np.argmin(np.abs(frames).mean(axis=1))) * frame + frame // 2
        spans.append((pos, cut))
        pos = cut
    spans.append((pos, n))
    return spans


def to_mp3(a: np.ndarray) -> bytes:
    enc = lameenc.Encoder()
    enc.set_bit_rate(32)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(5)
    return bytes(enc.encode(a.tobytes()) + enc.flush())


def _vi_429(r: httpx.Response) -> str:
    return "Gemini báo hết lượt cho các model văn bản. Thử lại sau ít phút (hoặc mai nếu hết lượt ngày)."


def model_list(used: list[str]) -> list[dict]:
    """['a','a','b'] -> [{'model':'a','count':2}, {'model':'b','count':1}] (first-use order)."""
    out: dict[str, int] = {}
    for m in used:
        out[m] = out.get(m, 0) + 1
    return [{"model": m, "count": n} for m, n in out.items()]


async def gemini_json(parts: list[dict], schema: dict, job: jobs.Job | None = None, model: str = "",
                      used: list | None = None, chain: list[str] | None = None) -> list:
    """generateContent with JSON output, falling back across a model chain on quota / overload.
    chain: the order to try (default TEXT_MODELS with GEMINI_TEXT_MODEL first).
    model: try this one first. used: the model that answered is appended here."""
    import time
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY trong backend/.env")
    preferred = model or ("" if chain else os.getenv("GEMINI_TEXT_MODEL", ""))
    chain = chain or TEXT_MODELS
    models = ([preferred] if preferred else []) + [m for m in chain if m != preferred]
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0.2},
    }
    last = ""
    async with httpx.AsyncClient(timeout=300) as c:
        for model in models:
            if _exhausted.get(model, 0) > time.time():
                continue
            for attempt in range(3):
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                t0 = time.time()
                try:
                    r = await c.post(url, json=body, headers={"x-goog-api-key": key})
                except httpx.HTTPError as e:
                    print(f"[gemini-text] {model} network error after {time.time() - t0:.1f}s: {e!r}", flush=True)
                    last = f"Lỗi mạng: {e}"
                    if job:
                        job.message = f"Mạng lỗi khi gọi {model}, thử lại…"
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                print(f"[gemini-text] {model} -> {r.status_code} in {time.time() - t0:.1f}s", flush=True)
                if r.status_code == 200:
                    try:
                        cand = r.json()["candidates"][0]
                        text = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
                        text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text)
                        data = json.loads(text)
                        if used is not None:
                            used.append(model)
                        return data
                    except (KeyError, IndexError, ValueError):
                        last = "Gemini trả về dữ liệu không hợp lệ"
                        continue
                if r.status_code == 429:
                    m = re.search(r'"retryDelay":\s*"(\d+)', r.text)
                    wait = int(m.group(1)) if m else 30
                    if "PerDay" in r.text or wait > 60:
                        _exhausted[model] = time.time() + max(wait, 3600)
                        last = _vi_429(r)
                        break
                    if job:
                        job.message = f"Gemini bận, chờ {wait}s…"
                    await asyncio.sleep(wait + 1)
                    continue
                if r.status_code in (500, 503):
                    last = f"Gemini quá tải ({r.status_code})"
                    if job:
                        job.message = f"{model} đang quá tải, thử lại sau {3 * (attempt + 1)}s…"
                    await asyncio.sleep(3 * (attempt + 1))
                    continue
                if r.status_code == 404:
                    last = f"Model {model} không khả dụng"
                    break
                if r.status_code == 400 and "safety" in r.text.lower():
                    raise RuntimeError("Gemini từ chối nội dung vì chính sách an toàn")
                if r.status_code == 400 and "not supported" in r.text.lower():
                    last = f"Model {model} không hỗ trợ yêu cầu này"
                    break
                raise RuntimeError(f"Gemini lỗi {r.status_code}: {r.text[:300]}")
    raise RuntimeError(last or "Không gọi được Gemini")


# ---------------------------------------------------------------- video/audio → SRT
CUE_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "start": {"type": "STRING", "description": "start time MM:SS.mmm from the beginning of this clip"},
            "end": {"type": "STRING", "description": "end time MM:SS.mmm"},
            "speaker": {"type": "STRING"},
            "text": {"type": "STRING"},
        },
        "required": ["start", "end", "text"],
    },
}


def transcribe_prompt(lang: str, speakers: bool, prev: str) -> str:
    p = [
        "Transcribe the speech in this audio clip into subtitle cues.",
        "Rules:",
        "- Write exactly what is said, in the original spoken language" + (f" (expected: {lang})" if lang else "") + ", with correct punctuation and diacritics. Do not translate or summarize.",
        "- Each cue is one natural phrase: at most ~7 seconds and ~90 characters. Split long sentences.",
        "- start/end are timestamps MM:SS.mmm measured from the beginning of THIS clip, as accurate as possible; cues must not overlap.",
        "- Skip music, silence and noises. If there is no speech, return an empty array.",
    ]
    if speakers:
        p.append("- Set speaker to a short label per distinct voice: A, B, C… (same person = same label).")
    else:
        p.append("- Leave speaker empty.")
    if prev:
        p.append(f"- For context, the previous clip ended with: \"{prev}\"")
    return "\n".join(p)


@router.post("/transcribe")
async def transcribe(file: UploadFile = File(...), lang: str = Form(""), speakers: bool = Form(False),
                     translate_to: str = Form("")):
    translate_to = translate_to.strip()[:40]
    suffix = Path(file.filename or "").suffix.lower() or ".bin"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    size = 0
    try:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD:
                raise HTTPException(413, "File quá lớn (tối đa 1 GB)")
            tmp.write(chunk)
    finally:
        tmp.close()

    async def work(job: jobs.Job):
        try:
            job.message = "Đang tách âm thanh…"
            a = await asyncio.to_thread(load_audio, tmp.name)
        finally:
            os.unlink(tmp.name)
        spans = split_points(a)
        job.total = len(spans)
        stt: list[str] = []
        cues = await transcribe_pcm(a, lang, speakers, job, used=stt)
        duration = len(a) / RATE
        out = {"srt": to_srt(cues), "cues": cues, "duration": round(duration, 1), "models": model_list(stt)}
        if translate_to and cues and translate_to.split("-")[0] != (lang or "").split("-")[0]:
            job.total += (len(cues) + BATCH - 1) // BATCH
            tr_used: list[str] = []
            tr = await translate_cues(cues, translate_to, "", job, source=lang, used=tr_used)
            out.update(translated_srt=to_srt(tr), translated_cues=tr, target=translate_to,
                       untranslated=sum(1 for a_, b_ in zip(cues, tr) if a_["text"] == b_["text"]),
                       translate_models=model_list(tr_used))
        return out

    job = jobs.start("transcribe", work, total=1)
    return {"job_id": job.id}


async def transcribe_pcm(a: np.ndarray, lang: str, speakers: bool, job: jobs.Job | None = None,
                         label: str = "Đang nhận dạng", used: list | None = None) -> list[dict]:
    """16 kHz mono PCM -> cues [{index, start, end, speaker, text}] (one Gemini request per ~5 min)."""
    spans = split_points(a)
    cues, prev = [], ""
    for i, (s0, s1) in enumerate(spans):
        if job:
            job.message = f"{label} đoạn {i + 1}/{len(spans)}…" if len(spans) > 1 else f"{label}…"
        mp3 = await asyncio.to_thread(to_mp3, a[s0:s1])
        parts = [{"inlineData": {"mimeType": "audio/mpeg", "data": base64.b64encode(mp3).decode()}},
                 {"text": transcribe_prompt(lang, speakers, prev)}]
        items = await gemini_json(parts, CUE_SCHEMA, job, used=used)
        off, clip = s0 / RATE, (s1 - s0) / RATE
        got = []
        for it in items if isinstance(items, list) else []:
            text = re.sub(r"\s+", " ", str(it.get("text", ""))).strip()
            if not text:
                continue
            st = min(max(parse_ts(it.get("start")), 0), clip)
            en = min(max(parse_ts(it.get("end")), st + 0.3), clip)
            got.append({"start": round(off + st, 3), "end": round(off + en, 3),
                        "speaker": str(it.get("speaker") or "").strip()[:12] if speakers else "", "text": text})
        got.sort(key=lambda c: c["start"])
        cues += got
        prev = got[-1]["text"] if got else ""
        if job:
            job.step()
    # no overlaps, sane durations
    for a_, b_ in zip(cues, cues[1:]):
        if a_["end"] > b_["start"]:
            a_["end"] = max(a_["start"] + 0.2, b_["start"] - 0.05)
    for i, c in enumerate(cues, 1):
        c["index"] = i
    return cues


# ---------------------------------------------------------------- SRT translation
class TranslateIn(BaseModel):
    srt: str = Field(min_length=1, max_length=2_000_000)
    target: str = Field(min_length=2, max_length=40)  # language code or name
    notes: str = Field("", max_length=500)


TR_SCHEMA = {
    "type": "ARRAY",
    "items": {"type": "OBJECT", "properties": {"id": {"type": "INTEGER"}, "text": {"type": "STRING"}},
              "required": ["id", "text"]},
}
BATCH = 80


@router.post("/srt/translate")
async def srt_translate(p: TranslateIn):
    cues = parse_srt(p.srt)
    if not cues:
        raise HTTPException(400, "Không tìm thấy block phụ đề hợp lệ")
    batches = [cues[i:i + BATCH] for i in range(0, len(cues), BATCH)]

    async def work(job: jobs.Job):
        used: list[str] = []
        out = await translate_cues(cues, p.target, p.notes, job, used=used)
        missing = sum(1 for a_, b_ in zip(cues, out) if a_["text"] == b_["text"])
        return {"srt": to_srt(out), "cues": out, "untranslated": missing, "models": model_list(used)}

    job = jobs.start("translate", work, total=len(batches))
    return {"job_id": job.id}


async def translate_cues(cues: list[dict], target: str, notes: str = "", job: jobs.Job | None = None,
                         model: str = "", source: str = "", used: list | None = None) -> list[dict]:
    """Translate cue texts in batches of BATCH (one request each), keeping ids and timings."""
    out = []
    for bi in range(0, len(cues), BATCH):
        batch = cues[bi:bi + BATCH]
        if job:
            job.message = f"Đang dịch {bi + 1}–{bi + len(batch)} / {len(cues)} câu…"
        data = [{"id": c["index"], "text": c["text"]} for c in batch]
        prompt = (
            f"Translate these subtitle lines" + (f" from '{source}'" if source else "")
            + f" into the language '{target}'.\n"
            "- Keep the meaning and tone; make it natural and concise for subtitles/dubbing "
            "(about the same speaking length as the original).\n"
            "- Return one item per input id, same ids, nothing merged or dropped.\n"
            "- Keep names, numbers and brand names as appropriate.\n"
            + (f"- Extra instructions: {notes}\n" if notes.strip() else "")
            + "Input JSON:\n" + json.dumps(data, ensure_ascii=False)
        )
        items = await gemini_json([{"text": prompt}], TR_SCHEMA, job, model, used, TRANSLATE_MODELS)
        got = {int(it["id"]): str(it.get("text", "")).strip() for it in items if isinstance(it, dict) and "id" in it}
        for c in batch:
            out.append({**c, "text": got.get(c["index"]) or c["text"]})
        if job:
            job.step()
    return out

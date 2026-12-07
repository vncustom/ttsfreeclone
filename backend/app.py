import io
import re
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from langdetect import DetectorFactory, LangDetectException, detect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")

from providers import edge, gemini, google_cloud, openai_tts  # noqa: E402  (after load_dotenv)
import audio  # noqa: E402
from store import AUDIO, db  # noqa: E402
import jobs  # noqa: E402
import tools  # noqa: E402
import voicelab  # noqa: E402
import subtitles  # noqa: E402
import media  # noqa: E402
import video  # noqa: E402
import slideshow  # noqa: E402
import slide_import  # noqa: E402
import dubbing  # noqa: E402
import files  # noqa: E402
import samples  # noqa: E402

FRONT = BASE.parent / "frontend" / "dist"

app = FastAPI(title="TTS Local")
app.include_router(tools.router)
app.include_router(voicelab.router)
app.include_router(subtitles.router)
app.include_router(video.router)
app.include_router(slideshow.router)
app.include_router(slide_import.router)
app.include_router(dubbing.router)
app.include_router(files.router)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Không tìm thấy job (có thể server đã khởi động lại)")
    return job.to_dict()


async def all_voices() -> list[dict]:
    return (gemini.list_voices() + await edge.list_voices() + await google_cloud.list_voices()
            + openai_tts.list_voices())


@app.get("/api/languages")
async def languages():
    counts: dict[str, int] = {}
    for v in await edge.list_voices():
        counts[v["lang"]] = counts.get(v["lang"], 0) + 1
    return [{"code": k, "voices": n} for k, n in sorted(counts.items())]


@app.get("/api/voices")
async def voices(lang: str = "vi"):
    con = db()
    fav = {r[0] for r in con.execute("SELECT voice_id FROM favorites")}
    # most recently used voices first (rank 0 = latest)
    recent = {r[0]: i for i, r in enumerate(con.execute(
        "SELECT voice_id FROM history GROUP BY voice_id ORDER BY MAX(id) DESC LIMIT 20"))}
    out = [v for v in await all_voices() if v["lang"] in (lang, "*")]
    # locale-specific voices first, then multilingual
    out.sort(key=lambda v: (v["lang"] == "*", v["provider"], v["name"]))
    return [{**v, "favorite": v["id"] in fav, "recent": recent.get(v["id"])} for v in out]


DetectorFactory.seed = 0
LANG_FIX = {"zh-cn": "zh", "zh-tw": "zh", "tl": "fil", "no": "nb", "iw": "he"}


class DetectIn(BaseModel):
    text: str


@app.post("/api/detect-language")
async def detect_language(d: DetectIn):
    sample = d.text.strip()[:2000]
    if not sample:
        raise HTTPException(400, "Chưa có văn bản")
    try:
        code = detect(sample)
    except LangDetectException:
        raise HTTPException(422, "Không nhận diện được ngôn ngữ")
    code = LANG_FIX.get(code, code)
    known = {v["lang"] for v in await edge.list_voices()}
    if code not in known:
        raise HTTPException(422, f"Nhận diện ra '{code}' nhưng chưa có giọng cho ngôn ngữ này")
    return {"lang": code}


def batch_files(batch: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{12}", batch):
        raise HTTPException(400, "Mã batch không hợp lệ")
    rows = db().execute("SELECT file FROM history WHERE batch=? ORDER BY file", (batch,)).fetchall()
    files = [r[0] for r in rows if (AUDIO / r[0]).exists()]
    if not files:
        raise HTTPException(404, "Không tìm thấy file của lần tạo này")
    return files


@app.get("/api/batch/{batch}/zip")
def batch_zip(batch: str):
    files = batch_files(batch)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for i, f in enumerate(files, 1):
            z.write(AUDIO / f, f"doan_{i:03d}{Path(f).suffix}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="tts_{batch}.zip"'})


@app.get("/api/batch/{batch}/merged")
def batch_merged(batch: str):
    """All paragraphs of one generation joined into a single MP3."""
    files = batch_files(batch)
    if any(not f.endswith(".mp3") for f in files):
        raise HTTPException(400, "Chỉ ghép được file MP3")
    out = AUDIO / Path(files[0]).parent / f"{batch}_all.mp3"
    if not out.exists():
        out.write_bytes(b"".join((AUDIO / f).read_bytes() for f in files))
    return FileResponse(out, media_type="audio/mpeg", filename=f"tts_{batch}_ghep.mp3")


class FavIn(BaseModel):
    voice_id: str
    favorite: bool


@app.post("/api/favorites")
def set_favorite(f: FavIn):
    with db() as con:
        if f.favorite:
            con.execute("INSERT OR IGNORE INTO favorites VALUES(?)", (f.voice_id,))
        else:
            con.execute("DELETE FROM favorites WHERE voice_id=?", (f.voice_id,))
    return {"ok": True}


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)
    voice_id: str
    voice_name: str = ""
    speed: float = Field(1.0, ge=0.5, le=2.0)
    pitch: int = Field(0, ge=-50, le=50)
    volume: int = Field(100, ge=0, le=200)
    style: str = ""          # Gemini only: style prompt
    model: str = ""          # Gemini only: model id
    mode: str = "single"     # single | paragraphs
    preview: bool = False    # preview: not stored in history, not kept in data/audio
    sample: bool = False     # preview of the voice's fixed sample sentence: made once, then replayed


async def synth_one(p: TTSIn, text: str) -> tuple[bytes, str]:
    provider, _, voice = p.voice_id.partition(":")
    if provider == "edge":
        return await edge.synthesize(text, voice, p.speed, p.pitch, p.volume)
    if provider in ("gemini", "gemini-vi", "gemini-my"):
        return await gemini.synthesize(text, p.voice_id, p.speed, p.style, p.model, p.volume)
    if provider == "gcloud":
        return await google_cloud.synthesize(text, voice, p.speed, p.pitch, p.volume)
    if provider == "openai":
        mp3, ext = await openai_tts.synthesize(text, voice, p.speed, p.style)
        if p.volume != 100:
            mp3 = audio.to_mp3(audio.gain(audio.decode_mp3(mp3), p.volume))
        return mp3, ext
    raise HTTPException(400, f"Nhà cung cấp không hỗ trợ: {provider}")


@app.post("/api/tts")
async def tts(p: TTSIn):
    text = p.text.strip()
    if p.mode == "paragraphs":
        parts = [s.strip() for s in re.split(r"\n\s*\n|\n", text) if s.strip()]
    else:
        parts = [text]
    if p.preview:
        # voice sample: one cached file per voice (+ settings); own text: a temporary file
        if p.sample:
            path, url = samples.voice_sample_path(p.voice_id, {
                "text": text, "speed": p.speed, "pitch": p.pitch, "volume": p.volume, "style": p.style, "model": p.model})
            if path.is_file():
                return {"batch": "", "items": [{"url": url, "text": text, "index": 1, "cached": True}]}
        try:
            data, ext = await synth_one(p, text)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(502, str(e))
        if not p.sample or ext != "mp3":
            path, url = samples.tmp_file(ext)
        path.write_bytes(data)
        return {"batch": "", "items": [{"url": url, "text": text, "index": 1}]}

    batch = uuid.uuid4().hex[:12]
    day = datetime.now().strftime("%Y%m%d")
    (AUDIO / day).mkdir(exist_ok=True)
    results = []
    for i, part in enumerate(parts, 1):
        try:
            audio, ext = await synth_one(p, part)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(502, str(e))
        rel = f"{day}/{batch}_{i:03d}.{ext}"
        (AUDIO / rel).write_bytes(audio)
        item = {"url": f"/audio/{rel}", "text": part, "index": i}
        with db() as con:
            cur = con.execute(
                "INSERT INTO history(created,text,voice_id,voice_name,file,chars,batch) VALUES(?,?,?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), part, p.voice_id, p.voice_name, rel, len(part), batch))
            item["id"] = cur.lastrowid
        results.append(item)
    return {"batch": batch, "items": results}


@app.get("/api/history")
def history(period: str = "last7days", page: int = 1, page_size: int = 10):
    now = datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    ranges = {
        "today": (today, None),
        "yesterday": (today - timedelta(days=1), today),
        "last7days": (today - timedelta(days=6), None),
        "last30days": (today - timedelta(days=29), None),
        "thisMonth": (today.replace(day=1), None),
        "all": (datetime(2000, 1, 1), None),
    }
    start, end = ranges.get(period, ranges["last7days"])
    where, args = "created >= ?", [start.isoformat()]
    if end:
        where += " AND created < ?"
        args.append(end.isoformat())
    con = db()
    total = con.execute(f"SELECT COUNT(*) FROM history WHERE {where}", args).fetchone()[0]
    rows = con.execute(f"SELECT * FROM history WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                       args + [page_size, (page - 1) * page_size]).fetchall()
    return {"total": total, "items": [{**dict(r), "url": f"/audio/{r['file']}"} for r in rows]}


@app.delete("/api/history/{hid}")
def delete_history(hid: int):
    con = db()
    row = con.execute("SELECT file FROM history WHERE id=?", (hid,)).fetchone()
    if not row:
        raise HTTPException(404)
    (AUDIO / row["file"]).unlink(missing_ok=True)
    with con:
        con.execute("DELETE FROM history WHERE id=?", (hid,))
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"gemini": gemini.enabled(), "gemini_models": gemini.MODELS, "gemini_default_model": gemini.default_model(),
            "gemini_quota_wait": gemini.quota_status(),
            "google": google_cloud.enabled(), "openai": openai_tts.enabled(),
            "ffmpeg": media.version()}


app.mount("/audio", StaticFiles(directory=AUDIO), name="audio")
app.mount("/samples", StaticFiles(directory=samples.SAMPLES), name="samples")
app.mount("/tmp-audio", StaticFiles(directory=samples.TMP), name="tmp-audio")

if FRONT.exists():
    app.mount("/assets", StaticFiles(directory=FRONT / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = FRONT / path
        return FileResponse(f if path and f.is_file() else FRONT / "index.html")

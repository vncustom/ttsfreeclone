"""Phase 3 tools: multi-voice, document, SRT and SSML to speech. Long work runs as jobs."""
import asyncio
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

import audio
import jobs
import media
import store
from engine import VoiceCfg, concurrency_for, is_gemini, run_limited, synth_many, synth_pcm

router = APIRouter(prefix="/api")


def finish(job: jobs.Job, pcm: np.ndarray, text: str, voice_id: str, voice_name: str, extra: dict | None = None) -> dict:
    """Encode, save to disk + history, and return the job result."""
    job.message = "Đang xuất MP3…"
    batch = store.new_batch()
    rel = store.save_audio(audio.to_mp3(pcm), "mp3", batch)
    store.add_history(text[:20000], voice_id, voice_name, rel, batch)
    return {"url": f"/audio/{rel}", "duration": round(audio.seconds(pcm), 2), "batch": batch, **(extra or {})}


def job_response(job: jobs.Job) -> dict:
    return {"job_id": job.id}


# ---------------------------------------------------------------- multi-voice
class Block(BaseModel):
    speaker: str
    text: str


class MultiIn(BaseModel):
    speakers: dict[str, VoiceCfg]
    blocks: list[Block] = Field(min_length=1, max_length=2000)
    gap_ms: int = Field(350, ge=0, le=5000)


@router.post("/multi")
async def multi(p: MultiIn):
    blocks = [b for b in p.blocks if b.text.strip()]
    if not blocks:
        raise HTTPException(400, "Kịch bản trống")
    missing = {b.speaker for b in blocks} - set(p.speakers)
    if missing:
        raise HTTPException(400, f"Chưa gán giọng cho: {', '.join(sorted(missing))}")

    async def work(job: jobs.Job):
        job.message = "Đang tạo giọng từng block…"
        fns = [lambda b=b: synth_pcm(p.speakers[b.speaker], b.text.strip()) for b in blocks]
        pcms = await run_limited(fns, concurrency_for([v.voice_id for v in p.speakers.values()]), job.step)
        parts, timeline, t = [], [], 0.0
        for b, pcm in zip(blocks, pcms):
            timeline.append({"speaker": b.speaker, "start": round(t, 2), "text": b.text.strip()})
            parts += [pcm, audio.silence(p.gap_ms)]
            t += audio.seconds(pcm) + p.gap_ms / 1000
        script = "\n".join(f"{b.speaker}: {b.text.strip()}" for b in blocks)
        names = ", ".join(dict.fromkeys(b.speaker for b in blocks))
        return finish(job, audio.concat(parts[:-1]), script, "multi", f"[Đa giọng] {names}", {"timeline": timeline})

    return job_response(jobs.start("multi", work, total=len(blocks)))


# ---------------------------------------------------------------- document
MAX_UPLOAD = 30 * 1024 * 1024


def clean_text(t: str) -> str:
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    t = re.sub(r"-\n(?=\w)", "", t)           # hyphenated line breaks
    t = re.sub(r"(?<![.!?:;\n])\n(?!\n)", " ", t)  # soft wraps inside a paragraph
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


@router.post("/document/extract")
async def document_extract(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File quá lớn (tối đa 30 MB)")
    ext = Path(file.filename or "").suffix.lower()
    pages = None
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            pages = len(reader.pages)
            text = "\n\n".join((pg.extract_text() or "") for pg in reader.pages)
            text = clean_text(text)
        elif ext == ".docx":
            import docx
            d = docx.Document(io.BytesIO(data))
            text = "\n\n".join(par.text.strip() for par in d.paragraphs if par.text.strip())
        elif ext in (".txt", ".md", ".text", ".srt", ".csv"):
            for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
                try:
                    text = data.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            text = clean_text(text) if ext != ".srt" else text
        else:
            raise HTTPException(400, "Chỉ hỗ trợ PDF, DOCX, TXT, MD")
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"Không đọc được file: {e}")
    if not text.strip():
        raise HTTPException(422, "Không trích được chữ nào (PDF scan dạng ảnh chưa được hỗ trợ)")
    return {"filename": file.filename, "pages": pages, "chars": len(text), "text": text}


def chunk_paragraphs(text: str, size: int) -> list[str]:
    out, cur = [], ""
    for para in [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]:
        if len(para) > size:  # split long paragraph on sentences
            for s in re.split(r"(?<=[.!?…])\s+", para):
                if len(cur) + len(s) + 1 > size and cur:
                    out.append(cur)
                    cur = ""
                cur = (cur + " " + s).strip()
            continue
        if len(cur) + len(para) + 2 > size and cur:
            out.append(cur)
            cur = ""
        cur = (cur + "\n\n" + para).strip()
    if cur:
        out.append(cur)
    return out


class DocIn(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)
    voice: VoiceCfg
    title: str = ""
    paragraph_pause_ms: int = Field(400, ge=0, le=5000)


@router.post("/document/tts")
async def document_tts(p: DocIn):
    chunks = chunk_paragraphs(p.text, 1500 if is_gemini(p.voice.voice_id) else 3000)

    async def work(job: jobs.Job):
        job.message = f"Đang đọc {len(chunks)} phần…"
        fns = [lambda c=c: synth_pcm(p.voice, c) for c in chunks]
        pcms = await run_limited(fns, concurrency_for([p.voice.voice_id]), job.step)
        parts = []
        for pcm in pcms:
            parts += [pcm, audio.silence(p.paragraph_pause_ms)]
        label = f"[Tài liệu] {p.title}" if p.title else "[Tài liệu]"
        return finish(job, audio.concat(parts), p.text, p.voice.voice_id, f"{label} · {p.voice.voice_name}")

    return job_response(jobs.start("document", work, total=len(chunks)))


# ---------------------------------------------------------------- SRT
TIME = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
SPEAKER = re.compile(r"^\s*\[([^\]]{1,40})\]\s*")


def _t(m: re.Match) -> float:
    h, mi, s, ms = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_srt(src: str) -> list[dict]:
    cues = []
    for block in re.split(r"\n\s*\n", src.replace("\r\n", "\n").replace("\r", "\n").strip()):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        ti = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if ti is None:
            continue
        times = TIME.findall(lines[ti])
        if len(times) < 2:
            continue
        start = _t(TIME.search(lines[ti]))
        end = _t(list(TIME.finditer(lines[ti]))[1])
        text = " ".join(lines[ti + 1:])
        text = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", text).strip()  # <i>, {\an8}
        speaker = ""
        m = SPEAKER.match(text)
        if m:
            speaker, text = m.group(1).strip(), text[m.end():].strip()
        if text:
            cues.append({"index": len(cues) + 1, "start": round(start, 3), "end": round(end, 3),
                         "speaker": speaker, "text": text})
    cues.sort(key=lambda c: c["start"])
    return cues


class SrtParseIn(BaseModel):
    srt: str = Field(max_length=5_000_000)


@router.post("/srt/parse")
def srt_parse(p: SrtParseIn):
    cues = parse_srt(p.srt)
    if not cues:
        raise HTTPException(422, "Không tìm thấy block phụ đề hợp lệ")
    return {"cues": cues, "speakers": sorted({c["speaker"] for c in cues if c["speaker"]})}


class Cue(BaseModel):
    start: float
    end: float
    text: str
    speaker: str = ""


class SrtIn(BaseModel):
    cues: list[Cue] = Field(min_length=1, max_length=20000)
    default_voice: VoiceCfg
    speaker_voices: dict[str, VoiceCfg] = {}
    fit: bool = True          # speed up a line that would overrun the next cue
    max_speed: float = Field(2.0, ge=1.0, le=3.0)


@router.post("/srt/tts")
async def srt_tts(p: SrtIn):
    cues = sorted([c for c in p.cues if c.text.strip()], key=lambda c: c.start)
    if not cues:
        raise HTTPException(400, "Không có phụ đề")

    def voice_for(c: Cue) -> VoiceCfg:
        return p.speaker_voices.get(c.speaker) or p.default_voice

    async def work(job: jobs.Job):
        job.message = f"Đang tạo giọng cho {len(cues)} block…"
        # Gemini: all blocks of one voice go in a few requests (quota is per request), cut at the pauses
        voices = [voice_for(c) for c in cues]
        texts = [c.text.strip() for c in cues]
        pcms = await synth_many(list(zip(voices, texts)), job.step)
        track, sped, late = await place_on_timeline([c.start for c in cues], [c.end for c in cues],
                                                   voices, texts, pcms, p.fit, p.max_speed, job)
        text = "\n".join((f"[{c.speaker}] " if c.speaker else "") + c.text for c in cues)
        return finish(job, track, text, p.default_voice.voice_id, f"[SRT] {len(cues)} block",
                      {"cues": len(cues), "sped_up": sped, "late": late})

    return job_response(jobs.start("srt", work, total=len(cues)))


def rooms_for(starts: list[float], ends: list[float]) -> list[float]:
    """Time each line may take: until the next line starts (last line: its own length)."""
    return [max(0.2, (starts[i + 1] if i + 1 < len(starts) else ends[i]) - starts[i]) for i in range(len(starts))]


async def place_on_timeline(starts: list[float], ends: list[float], voices: list[VoiceCfg], texts: list[str],
                            pcms: list[np.ndarray], fit: bool, max_speed: float,
                            job: jobs.Job | None = None) -> tuple[np.ndarray, int, int]:
    """Speed up lines that overrun the next one, then lay them out at their start times.
    Returns (track, lines sped up, lines that still start late)."""
    pcms = list(pcms)
    rooms = rooms_for(starts, ends)
    over = [i for i, pcm in enumerate(pcms) if fit and audio.seconds(pcm) > rooms[i] + 0.05]
    redo = [i for i in over if not is_gemini(voices[i].voice_id)]
    squeeze = [i for i in over if i not in redo]
    if redo:
        if job:
            job.message = f"Đang tăng tốc {len(redo)} câu cho khớp thời gian…"
            job.total += len(redo)

        async def faster(i: int):
            need = audio.seconds(pcms[i]) / rooms[i] * 1.03
            return await synth_pcm(voices[i], texts[i], speed=min(max_speed, voices[i].speed * need))

        limit = concurrency_for([voices[i].voice_id for i in redo])
        for i, pcm in zip(redo, await run_limited([lambda i=i: faster(i) for i in redo], limit,
                                                  job.step if job else None)):
            pcms[i] = pcm
    for i in squeeze:   # Gemini has no speed control: stretch the audio instead (no extra request)
        f = min(max_speed, audio.seconds(pcms[i]) / rooms[i] * 1.02)
        pcms[i] = await asyncio.to_thread(media.tempo, pcms[i], f)

    if job:
        job.message = "Đang ghép theo timeline…"
    total = max(max(ends, default=0), 0) + 1
    pos_list, cursor, late = [], 0.0, 0
    for st, pcm in zip(starts, pcms):
        pos = max(st, cursor)
        if pos - st > 0.15:
            late += 1
        pos_list.append(pos)
        cursor = pos + audio.seconds(pcm)
        total = max(total, cursor + 0.5)
    track = np.zeros(int(total * audio.RATE), dtype=np.int16)
    for pos, pcm in zip(pos_list, pcms):
        s = int(pos * audio.RATE)
        track[s:s + len(pcm)] = pcm[: len(track) - s]
    return track, len(redo) + len(squeeze), late


# ---------------------------------------------------------------- SSML
RATE_WORDS = {"x-slow": 0.6, "slow": 0.8, "medium": 1.0, "default": 1.0, "fast": 1.25, "x-fast": 1.5}
PITCH_WORDS = {"x-low": -20, "low": -10, "medium": 0, "default": 0, "high": 10, "x-high": 20}
VOL_WORDS = {"silent": 0, "x-soft": 40, "soft": 70, "medium": 100, "default": 100, "loud": 140, "x-loud": 180}
BREAK_WORDS = {"none": 0, "x-weak": 100, "weak": 200, "medium": 400, "strong": 700, "x-strong": 1000}


def _rate(v: str, cur: float) -> float:
    v = v.strip().lower()
    if v in RATE_WORDS:
        return RATE_WORDS[v]
    m = re.fullmatch(r"([+-]?)(\d+(?:\.\d+)?)%", v)
    if m:
        n = float(m.group(2)) / 100
        return cur * (1 + n) if m.group(1) == "+" else cur * (1 - n) if m.group(1) == "-" else n
    return float(v)


def _pitch(v: str, cur: int) -> int:
    v = v.strip().lower()
    if v in PITCH_WORDS:
        return PITCH_WORDS[v]
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)(hz|st|%)", v)
    if not m:
        raise ValueError(f"pitch không hợp lệ: {v}")
    n, unit = float(m.group(1)), m.group(2)
    return cur + int(n if unit == "hz" else n * 6 if unit == "st" else n * 2)


def _volume(v: str, cur: int) -> int:
    v = v.strip().lower()
    if v in VOL_WORDS:
        return VOL_WORDS[v]
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)(db|%)?", v)
    if not m:
        raise ValueError(f"volume không hợp lệ: {v}")
    n, unit = float(m.group(1)), m.group(2)
    if unit == "db":
        return int(cur * 10 ** (n / 20))
    if unit == "%" and v[0] in "+-":
        return int(cur * (1 + n / 100))
    return int(n)


def _ms(v: str) -> int:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(ms|s)\s*", v.lower())
    if not m:
        raise ValueError(f"time không hợp lệ: {v}")
    return int(float(m.group(1)) * (1000 if m.group(2) == "s" else 1))


def resolve_voice_name(name: str, voices: list[dict]) -> str:
    ids = {v["id"] for v in voices}
    for cand in (name, f"edge:{name}", f"gemini:{name}", f"gemini-vi:{name}", f"gemini-my:{name}",
                 f"gcloud:{name}", f"openai:{name}"):
        if cand in ids:
            return cand
    raise ValueError(f"Không tìm thấy giọng: {name}")


def parse_ssml(src: str, default: VoiceCfg, voices: list[dict]) -> list[tuple]:
    """Return a list of ('text', text, VoiceCfg, speed, pitch, volume) and ('break', ms)."""
    src = src.strip()
    if not src.startswith("<speak"):
        src = f"<speak>{src}</speak>"
    src = re.sub(r"\sxmlns(:\w+)?=\"[^\"]*\"", "", src)  # drop namespaces
    try:
        root = ET.fromstring(src)
    except ET.ParseError as e:
        line, col = e.position
        raise ValueError(f"SSML sai cú pháp ở dòng {line}, cột {col} ({e})")
    segs: list[tuple] = []

    def add_text(t: str | None, ctx: dict):
        if t and t.strip():
            segs.append(("text", re.sub(r"\s+", " ", t).strip(), ctx["voice"], ctx["speed"], ctx["pitch"], ctx["volume"]))

    def walk(el: ET.Element, ctx: dict):
        tag = el.tag.split("}")[-1].lower()
        ctx = dict(ctx)
        a = {k.split("}")[-1]: v for k, v in el.attrib.items()}
        if tag == "break":
            segs.append(("break", _ms(a["time"]) if "time" in a else BREAK_WORDS.get(a.get("strength", "medium"), 400)))
            add_text(el.tail, parent_ctx[-1])
            return
        if tag == "voice" and "name" in a:
            ctx["voice"] = ctx["voice"].model_copy(update={"voice_id": resolve_voice_name(a["name"], voices), "style": a.get("style", "")})
        if tag == "prosody":
            if "rate" in a:
                ctx["speed"] = _rate(a["rate"], ctx["speed"])
            if "pitch" in a:
                ctx["pitch"] = _pitch(a["pitch"], ctx["pitch"])
            if "volume" in a:
                ctx["volume"] = _volume(a["volume"], ctx["volume"])
        if tag == "emphasis":
            lvl = a.get("level", "moderate")
            ctx["volume"] = int(ctx["volume"] * {"strong": 1.25, "moderate": 1.1, "reduced": 0.85, "none": 1}.get(lvl, 1.1))
            if lvl == "strong":
                ctx["speed"] *= 0.9
        if tag == "p" and segs and segs[-1][0] != "break":
            segs.append(("break", 500))
        if tag == "sub":
            add_text(a.get("alias") or el.text, ctx)
        elif tag == "say-as":
            t = (el.text or "").strip()
            kind = a.get("interpret-as", "").lower()
            if kind in ("characters", "spell-out", "verbatim", "digits", "telephone"):
                t = " ".join(ch for ch in t if not ch.isspace())
            add_text(t, ctx)
        else:
            add_text(el.text, ctx)
            parent_ctx.append(ctx)
            for child in el:
                walk(child, ctx)
            parent_ctx.pop()
        if tag == "p":
            segs.append(("break", 500))
        elif tag == "s":
            segs.append(("break", 250))
        add_text(el.tail, parent_ctx[-1])

    base = {"voice": default, "speed": default.speed, "pitch": default.pitch, "volume": default.volume}
    parent_ctx = [base]
    walk(root, base)
    # merge neighbouring text with identical settings
    merged: list[tuple] = []
    for s in segs:
        if s[0] == "text" and not any(ch.isalnum() for ch in s[1]):
            # punctuation alone can't be spoken: attach it to the previous text
            prev = next((i for i in range(len(merged) - 1, -1, -1) if merged[i][0] == "text"), None)
            if prev is not None:
                merged[prev] = ("text", merged[prev][1] + s[1], *merged[prev][2:])
            continue
        if merged and s[0] == "text" and merged[-1][0] == "text" and merged[-1][2:] == s[2:]:
            merged[-1] = ("text", merged[-1][1] + " " + s[1], *s[2:])
        else:
            merged.append(s)
    for s in merged:
        if s[0] == "text" and not 0.3 <= s[3] <= 3.0:
            raise ValueError(f"Tốc độ {s[3]:.2f} ngoài khoảng 0.3–3.0")
    return merged


class SsmlIn(BaseModel):
    ssml: str = Field(min_length=1, max_length=200_000)
    voice: VoiceCfg
    check_only: bool = False


@router.post("/ssml")
async def ssml(p: SsmlIn):
    from app import all_voices
    try:
        segs = parse_ssml(p.ssml, p.voice, await all_voices())
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e))
    texts = [s for s in segs if s[0] == "text"]
    if not texts:
        raise HTTPException(422, "SSML không có nội dung để đọc")
    summary = {
        "segments": len(texts),
        "breaks": sum(1 for s in segs if s[0] == "break"),
        "voices": sorted({s[2].voice_id for s in texts}),
        "chars": sum(len(s[1]) for s in texts),
        "plan": [{"type": "break", "ms": s[1]} if s[0] == "break" else
                 {"type": "text", "text": s[1][:120], "voice": s[2].voice_id, "speed": round(s[3], 2),
                  "pitch": s[4], "volume": s[5]} for s in segs][:300],
    }
    if p.check_only:
        return summary

    async def work(job: jobs.Job):
        job.message = "Đang tạo từng đoạn SSML…"
        fns = [lambda s=s: synth_pcm(s[2], s[1], speed=s[3], pitch=s[4], volume=s[5]) for s in texts]
        pcms = iter(await run_limited(fns, concurrency_for(summary["voices"]), job.step))
        parts = [audio.silence(s[1]) if s[0] == "break" else next(pcms) for s in segs]
        plain = " ".join(s[1] for s in texts)
        return finish(job, audio.concat(parts), plain, p.voice.voice_id, "[SSML] " + ", ".join(summary["voices"])[:120])

    return job_response(jobs.start("ssml", work, total=len(texts)))

"""Images + narration → video (ffmpeg): per-scene stills, Ken Burns zoom, crossfades,
exact sentence-timed subtitles, optional background music."""
import asyncio
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError

import audio
import files
import jobs
import media
import store
from engine import VoiceCfg, synth_many
from subtitles import to_srt

router = APIRouter(prefix="/api")

FPS = 30
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
LEAD, GAP = 0.3, 0.2          # seconds of silence before a scene's speech / between sentences
MAX_SCENES = 200
MAX_IMAGE = 30 * 1024 * 1024
MAX_MUSIC = 50 * 1024 * 1024


class Scene(BaseModel):
    image: int = -1                       # index into uploaded images, -1 = plain background
    text: str = Field("", max_length=5000)
    duration: float = Field(4.0, ge=1, le=60)   # used when there is no text
    voice: str = ""                       # key into the extra voices; "" = main voice


class Options(BaseModel):
    aspect: str = "16:9"
    fit: str = "blur"                     # blur | cover | contain
    kenburns: bool = True
    transition: float = Field(0.5, ge=0, le=2)
    pad: float = Field(0.6, ge=0, le=5)   # silence after each scene's speech
    subtitles: bool = True
    sub_size: int = Field(100, ge=50, le=200)   # % of the default size
    sub_color: str = Field("#FFFFFF", pattern=r"^#[0-9a-fA-F]{6}$")
    sub_outline: float = Field(1.0, ge=0, le=5)  # outline width (ASS units, ~3.75 px at 1080p)
    sub_outline_color: str = Field("#000000", pattern=r"^#[0-9a-fA-F]{6}$")
    sub_shadow: float = Field(0, ge=0, le=4)
    sub_bold: bool = True
    sub_box: bool = False                       # dark box behind the text instead of an outline
    sub_box_opacity: int = Field(60, ge=0, le=100)
    sub_position: str = "bottom"                # bottom | middle | top
    music_volume: float = Field(0.12, ge=0, le=1)


# ---------------------------------------------------------------- text → timed sentences
def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?…;:])\s+", text)
    out = []
    for p in parts:
        while len(p) > 160:                       # very long sentence: cut at a comma/space
            cut = max(p.rfind(", ", 0, 140), p.rfind(" ", 0, 140))
            if cut < 40:
                break
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if p:
            out.append(p)
    return out


def display_lines(text: str, start: float, end: float, limit: int) -> list[dict]:
    """Split one spoken sentence into subtitle cues of <= limit chars, time shared by length."""
    words, chunks, cur = text.split(" "), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > limit:
            chunks.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        chunks.append(cur)
    total = sum(len(c) for c in chunks) or 1
    out, t = [], start
    for c in chunks:
        d = (end - start) * len(c) / total
        out.append({"start": round(t, 3), "end": round(t + d, 3), "text": c})
        t += d
    return out


# ---------------------------------------------------------------- ffmpeg pieces
def fit_filter(fit: str, w: int, h: int) -> str:
    if fit == "cover":
        return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    if fit == "contain":
        return (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1")
    return (f"split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"boxblur=30:3,eq=brightness=-0.12[bg];[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")


def make_still(src: str | None, dst: str, fit: str, w: int, h: int, cwd: str) -> None:
    if src is None:
        media.run(["-f", "lavfi", "-i", f"color=c=0x111827:s={w}x{h}", "-frames:v", "1", dst], cwd=cwd)
    else:
        media.run(["-i", src, "-filter_complex", fit_filter(fit, w, h), "-frames:v", "1", dst], cwd=cwd)


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    """'#RRGGBB' -> ASS '&HAABBGGRR' (alpha 0 = opaque, 255 = invisible)."""
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def sub_style(opt: Options, w: int, h: int) -> str:
    size = round((11 if h > w else 18) * opt.sub_size / 100)
    align = {"bottom": 2, "middle": 5, "top": 8}.get(opt.sub_position, 2)
    if opt.sub_box:   # BorderStyle 3: opaque box in OutlineColour, Outline = padding around the text
        border = (f"BorderStyle=3,Outline={max(opt.sub_outline, 0.6):g},Shadow=0,"
                  f"OutlineColour={ass_color(opt.sub_outline_color, round(255 * (1 - opt.sub_box_opacity / 100)))},"
                  f"BackColour={ass_color(opt.sub_outline_color, round(255 * (1 - opt.sub_box_opacity / 100)))}")
    else:
        border = (f"BorderStyle=1,Outline={opt.sub_outline:g},Shadow={opt.sub_shadow:g},"
                  f"OutlineColour={ass_color(opt.sub_outline_color)},BackColour=&H80000000")
    return (f"FontName=Arial,FontSize={size},Bold={1 if opt.sub_bold else 0},"
            f"PrimaryColour={ass_color(opt.sub_color)},{border},Alignment={align},"
            f"MarginV={40 if h > w else 22},MarginL=12,MarginR=12")


def video_args(n: int, lengths: list[float], offsets: list[float], opt: Options, w: int, h: int,
               total: float, has_music: bool, subs: bool) -> list[str]:
    args, fc = [], []
    for i, L in enumerate(lengths):
        frames = int(np.ceil(L * FPS))
        if opt.kenburns:
            args += ["-i", f"s{i:03d}.png"]
            z = (f"1+0.12*on/{frames}" if i % 2 == 0 else f"1.12-0.12*on/{frames}")
            fc.append(f"[{i}:v]zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}"
                      f":s={w}x{h}:fps={FPS},setsar=1,format=yuv420p[v{i}]")
        else:
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L:.3f}", "-i", f"s{i:03d}.png"]
            fc.append(f"[{i}:v]setsar=1,format=yuv420p[v{i}]")
    last = "v0"
    for i in range(1, n):
        if opt.transition > 0:
            fc.append(f"[{last}][v{i}]xfade=transition=fade:duration={opt.transition:.2f}:offset={offsets[i]:.3f}[x{i}]")
        else:
            fc.append(f"[{last}][v{i}]concat=n=2:v=1:a=0[x{i}]")
        last = f"x{i}"
    if subs:
        fc.append(f"[{last}]subtitles=subs.srt:charenc=UTF-8:force_style='{sub_style(opt, w, h)}'[vout]")
        last = "vout"
    args += ["-i", "voice.mp3"]
    fc.append(f"[{n}:a]apad[voice]")
    if has_music:
        args += ["-stream_loop", "-1", "-i", "music"]
        fade = max(0.0, total - 2)
        fc.append(f"[{n + 1}:a]volume={opt.music_volume:.2f},afade=t=out:st={fade:.2f}:d=2[m]")
        fc.append("[voice][m]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        fc.append("[voice]anull[aout]")
    args += ["-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", "[aout]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", "out.mp4"]
    return args


# ---------------------------------------------------------------- endpoint
@router.post("/slideshow")
async def slideshow(
    images: list[UploadFile] = File(default=[]),
    music: UploadFile | None = File(default=None),
    scenes: str = Form(...),
    voice: str = Form(...),
    options: str = Form("{}"),
    voices: str = Form("{}"),
):
    try:
        sc = [Scene(**s) for s in json.loads(scenes)]
        v = VoiceCfg(**json.loads(voice))
        opt = Options(**json.loads(options))
        extra = {k: VoiceCfg(**x) for k, x in json.loads(voices).items()}
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, f"Dữ liệu không hợp lệ: {e}")
    if not sc:
        raise HTTPException(400, "Chưa có cảnh nào")
    if len(sc) > MAX_SCENES:
        raise HTTPException(400, f"Tối đa {MAX_SCENES} cảnh")
    if opt.aspect not in SIZES or opt.fit not in ("blur", "cover", "contain"):
        raise HTTPException(400, "Tuỳ chọn khung hình không hợp lệ")
    if any(s.voice and s.voice not in extra for s in sc):
        raise HTTPException(400, "Cảnh dùng giọng không tồn tại")
    if any(s.image >= len(images) for s in sc):
        raise HTTPException(400, "Cảnh tham chiếu ảnh không tồn tại")

    work = Path(tempfile.mkdtemp(prefix="slides_"))
    try:
        img_files = []
        for i, f in enumerate(images):
            data = await f.read()
            if len(data) > MAX_IMAGE:
                raise HTTPException(413, f"Ảnh {f.filename} quá lớn (tối đa 30 MB)")
            p = work / f"img{i:03d}{Path(f.filename or '').suffix.lower() or '.png'}"
            p.write_bytes(data)
            img_files.append(p.name)
        has_music = False
        if music is not None and music.filename:
            data = await music.read()
            if len(data) > MAX_MUSIC:
                raise HTTPException(413, "Nhạc nền quá lớn (tối đa 50 MB)")
            (work / "music").write_bytes(data)
            has_music = True
    except HTTPException:
        shutil.rmtree(work, ignore_errors=True)
        raise

    # One audio per sentence, so subtitles match exactly. Gemini reads many sentences per request
    # (quota is per request) and the audio is cut at the pauses between them.
    units = [sentences(s.text) for s in sc]
    n_calls = sum(len(u) for u in units)

    async def run(job: jobs.Job):
        try:
            w, h = SIZES[opt.aspect]
            sw, sh = (w * 2, h * 2) if opt.kenburns else (w, h)
            job.total = n_calls + len(sc) + 100
            job.message = f"Đang tạo giọng đọc ({n_calls} câu)…"
            flat = [(si, t) for si, u in enumerate(units) for t in u]
            pcs = await synth_many([(extra.get(sc[si].voice) or v, t) for si, t in flat], job.step)

            # build narration + per-scene durations + subtitle cues
            limit = 42 if h > w else 70
            pieces, cues, durations, t0, k = [], [], [], 0.0, 0
            for si, s in enumerate(sc):
                scene_pcm = [audio.silence(int(LEAD * 1000))]
                t = t0 + LEAD
                for text in units[si]:
                    pcm = pcs[k]
                    k += 1
                    d = audio.seconds(pcm)
                    cues += display_lines(text, t, t + d, limit)
                    scene_pcm += [pcm, audio.silence(int(GAP * 1000))]
                    t += d + GAP
                spoken = t - t0
                dur = max(spoken + opt.pad, 2.0) if units[si] else s.duration
                fill = dur - audio.seconds(audio.concat(scene_pcm))
                if fill > 0:
                    scene_pcm.append(audio.silence(int(fill * 1000)))
                pieces.append(audio.concat(scene_pcm))
                durations.append(dur)
                t0 += dur
            voice_pcm = audio.concat(pieces)
            total = sum(durations)
            (work / "voice.mp3").write_bytes(audio.to_mp3(voice_pcm))
            subs = opt.subtitles and bool(cues)
            if cues:
                (work / "subs.srt").write_text(to_srt(cues), encoding="utf-8")

            job.message = "Đang dựng khung hình…"
            for i, s in enumerate(sc):
                src = img_files[s.image] if s.image >= 0 else None
                await asyncio.to_thread(make_still, src, f"s{i:03d}.png", opt.fit, sw, sh, str(work))
                job.step()

            T = opt.transition if len(sc) > 1 else 0
            lengths = [d + (T if i < len(sc) - 1 else 0) for i, d in enumerate(durations)]
            offsets = [0.0] + [sum(durations[:i]) for i in range(1, len(sc))]
            args = video_args(len(sc), lengths, offsets, opt.model_copy(update={"transition": T}), w, h,
                              total, has_music, subs)
            job.message = "Đang xuất video…"
            base_done = job.done

            def prog(f: float):
                job.done = base_done + int(f * 100)
            await asyncio.to_thread(media.run, args, total, prog, str(work))

            batch = store.new_batch()
            day = datetime.now().strftime("%Y%m%d")
            (store.AUDIO / day).mkdir(exist_ok=True)
            rel = f"{day}/{batch}_001_video.mp4"
            shutil.move(str(work / "out.mp4"), store.AUDIO / rel)
            srt_rel = None
            if cues:
                srt_rel = f"{day}/{batch}_001_video.srt"
                shutil.copy(work / "subs.srt", store.AUDIO / srt_rel)
            mp3_rel = f"{day}/{batch}_001_voice.mp3"
            shutil.copy(work / "voice.mp3", store.AUDIO / mp3_rel)
            first = next((s.text.strip() for s in sc if s.text.strip()), "")
            files.write_meta(f"{day}/{batch}_001_video", {
                "title": f"{len(sc)} cảnh · " + (first[:100] + ("…" if len(first) > 100 else "") if first else "không lời")})
            job.done = job.total
            return {"url": f"/audio/{rel}", "srt_url": f"/audio/{srt_rel}" if srt_rel else None,
                    "voice_url": f"/audio/{mp3_rel}", "duration": round(total, 2),
                    "size": (store.AUDIO / rel).stat().st_size, "scenes": len(sc), "cues": len(cues)}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    job = jobs.start("slideshow", run, total=n_calls + len(sc) + 100)
    return {"job_id": job.id}

"""Video dubbing: put a generated voice track (and optionally subtitles) onto a video with ffmpeg."""
import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

import jobs
import media
import store
from subtitles import to_srt

router = APIRouter(prefix="/api")
MAX_UPLOAD = 4 * 1024 * 1024 * 1024  # 4 GB


def audio_path(url: str) -> Path:
    """'/audio/20261206/x.mp3' -> file inside data/audio (no escaping the folder)."""
    rel = url.split("/audio/", 1)[-1]
    p = (store.AUDIO / rel).resolve()
    if store.AUDIO.resolve() not in p.parents or not p.is_file():
        raise HTTPException(400, "Không tìm thấy file audio lồng tiếng")
    return p


ISO3 = {"vi": "vie", "en": "eng", "zh": "zho", "ja": "jpn", "ko": "kor", "th": "tha", "id": "ind", "fr": "fra",
        "de": "deu", "es": "spa", "pt": "por", "it": "ita", "ru": "rus", "hi": "hin", "ar": "ara"}


def build_args(video: str, dub: str, info: dict, orig_volume: float, dub_volume: float,
               subs: str, srt_name: str | None, sub_lang: str = "vi") -> list[str]:
    args = ["-i", video, "-i", dub]
    if subs == "soft" and srt_name:
        args += ["-i", srt_name]
    fc = [f"[1:a]volume={dub_volume:.2f},apad[dub]"]
    if info["has_audio"] and orig_volume > 0:
        fc.append(f"[0:a]volume={orig_volume:.2f}[orig]")
        fc.append("[orig][dub]amix=inputs=2:duration=longest:normalize=0[aout]")
    else:
        fc.append("[dub]anull[aout]")
    if subs == "burn" and srt_name:
        style = "FontName=Arial,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=24"
        fc.append(f"[0:v]subtitles={srt_name}:charenc=UTF-8:force_style='{style}'[vout]")
        args += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "[aout]",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    else:
        args += ["-filter_complex", ";".join(fc), "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy"]
    if subs == "soft" and srt_name:
        args += ["-map", "2:s", "-c:s", "mov_text", "-metadata:s:s:0", f"language={ISO3.get(sub_lang, 'und')}"]
    # keep the video's length: the padded voice track is cut where the picture ends
    args += ["-c:a", "aac", "-b:a", "192k", "-t", f"{info['duration']:.3f}", "-movflags", "+faststart", "out.mp4"]
    return args


@router.post("/dub")
async def dub(
    file: UploadFile = File(...),
    audio_url: str = Form(...),
    cues: str = Form("[]"),               # JSON [{start,end,text}] for subtitles
    orig_volume: float = Form(0.15),      # 0..1 original soundtrack level
    dub_volume: float = Form(1.0),
    subs: str = Form("none"),             # none | soft | burn
):
    if subs not in ("none", "soft", "burn"):
        raise HTTPException(400, "subs phải là none | soft | burn")
    dub_file = audio_path(audio_url)
    work_dir = Path(tempfile.mkdtemp(prefix="dub_"))
    video = work_dir / ("in" + (Path(file.filename or "").suffix.lower() or ".mp4"))
    size = 0
    with open(video, "wb") as fh:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD:
                shutil.rmtree(work_dir, ignore_errors=True)
                raise HTTPException(413, "Video quá lớn (tối đa 4 GB)")
            fh.write(chunk)
    srt_name = None
    if subs != "none":
        try:
            items = [{"start": float(c["start"]), "end": float(c["end"]), "text": str(c["text"]).strip()}
                     for c in json.loads(cues) if str(c.get("text", "")).strip()]
        except (ValueError, KeyError, TypeError):
            shutil.rmtree(work_dir, ignore_errors=True)
            raise HTTPException(400, "Dữ liệu phụ đề không hợp lệ")
        if items:
            (work_dir / "subs.srt").write_text(to_srt(items), encoding="utf-8")
            srt_name = "subs.srt"

    async def work(job: jobs.Job):
        try:
            job.message = "Đang đọc video…"
            info = await asyncio.to_thread(media.probe, str(video))
            if not info["has_video"]:
                raise RuntimeError("File không có hình (hãy chọn file video)")
            args = build_args(video.name, str(dub_file), info, max(0.0, min(orig_volume, 2.0)),
                              max(0.0, min(dub_volume, 3.0)), subs, srt_name)
            job.message = "Đang ghép tiếng" + (" và in phụ đề (mã hoá lại hình, hơi lâu)…" if subs == "burn" else "…")

            def prog(f: float):
                job.done = int(f * 100)
            try:
                await asyncio.to_thread(media.run, args, info["duration"], prog, str(work_dir))
            except RuntimeError:
                if subs == "burn":
                    raise
                # the source video codec cannot go into MP4 as-is: re-encode the picture
                job.message = "Định dạng hình không hợp MP4, đang mã hoá lại…"
                i = args.index("copy")
                args[i - 1:i + 1] = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
                await asyncio.to_thread(media.run, args, info["duration"], prog, str(work_dir))
            job.done = 100
            batch = store.new_batch()
            day = store.datetime.now().strftime("%Y%m%d")
            (store.AUDIO / day).mkdir(exist_ok=True)
            rel = f"{day}/{batch}_001_dub.mp4"
            shutil.move(str(work_dir / "out.mp4"), store.AUDIO / rel)
            return {"url": f"/audio/{rel}", "duration": round(info["duration"], 2),
                    "size": (store.AUDIO / rel).stat().st_size}
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    job = jobs.start("dub", work, total=100)
    return {"job_id": job.id}

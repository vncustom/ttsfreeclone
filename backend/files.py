"""Manage everything the app writes to data/audio: list by job ("group" = one batch id), delete, clean up.

File names are <day>/<batch>_<index><suffix>.<ext>. A group's kind comes from the suffix:
  _dub*    Lồng tiếng          _video* / _voice   Ảnh → Video
  in history                    Giọng nói (TTS, đa giọng, tài liệu, SRT, SSML)
  otherwise                     Nghe thử (left over from older versions; removed at startup)
Voice samples live in data/samples (see samples.py); old _sample files are never listed or deleted here.
A <batch>_001_dub.json / _video.json next to the outputs keeps a title for the list.
"""
import json
import re
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import samples
from store import AUDIO, db

router = APIRouter(prefix="/api")

NAME = re.compile(r"^([0-9a-f]{12})_\d{3}(.*)\.([A-Za-z0-9]+)$")
BATCH = re.compile(r"^[0-9a-f]{12}$")
KIND_LABEL = {"dubbing": "Lồng tiếng", "slideshow": "Ảnh → Video", "tts": "Giọng nói", "preview": "Nghe thử"}
PREVIEW_TTL = 24 * 3600


def write_meta(rel_stem: str, meta: dict) -> None:
    """rel_stem like '20261207/abc_001_dub' -> writes abc_001_dub.json beside the outputs."""
    (AUDIO / f"{rel_stem}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def _scan() -> dict[str, dict]:
    groups: dict[str, dict] = {}
    for day_dir in AUDIO.iterdir():
        if not day_dir.is_dir():
            continue
        for p in day_dir.iterdir():
            m = NAME.match(p.name)
            if not m or not p.is_file():
                continue
            batch, suffix, ext = m.group(1), m.group(2), m.group(3).lower()
            if suffix.startswith("_sample"):
                continue
            st = p.stat()
            g = groups.setdefault(batch, {"batch": batch, "day": day_dir.name, "files": [], "size": 0,
                                          "mtime": 0.0, "suffixes": set(), "meta": {}})
            if ext == "json":
                try:
                    g["meta"] = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    pass
            else:
                g["files"].append({"name": p.name, "url": f"/audio/{day_dir.name}/{p.name}", "size": st.st_size, "ext": ext})
            g["size"] += st.st_size
            g["mtime"] = max(g["mtime"], st.st_mtime)
            g["suffixes"].add(suffix)
    return groups


def _history_by_batch() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in db().execute("SELECT id, created, text, voice_name, batch FROM history"):
        out.setdefault(r["batch"], []).append(dict(r))
    return out


def list_groups() -> list[dict]:
    groups, hist = _scan(), _history_by_batch()
    out = []
    for b, g in groups.items():
        suf = g["suffixes"]
        h = hist.get(b, [])
        meta = g["meta"]
        if any(s.startswith("_dub") for s in suf):
            kind = "dubbing"
            title = meta.get("title") or "Video lồng tiếng"
        elif any(s.startswith("_video") for s in suf):
            kind = "slideshow"
            title = meta.get("title") or "Video từ ảnh"
        elif h:
            kind = "tts"
            first = h[0]
            text = " ".join(x["text"] for x in h)
            title = (first["voice_name"] or "") + " · " + (text[:140] + ("…" if len(text) > 140 else ""))
        else:
            kind = "preview"
            title = "Nghe thử giọng"
        files = sorted(g["files"], key=lambda f: f["name"])
        main = next((f for f in files if f["ext"] == "mp4"), None) or next((f for f in files if f["ext"] in ("mp3", "wav")), None)
        out.append({
            "batch": b, "kind": kind, "kind_label": KIND_LABEL[kind], "title": title.strip(" ·"),
            "created": datetime.fromtimestamp(g["mtime"]).isoformat(timespec="seconds"),
            "size": g["size"], "files": files, "main_url": main["url"] if main else None,
            "main_ext": main["ext"] if main else None, "history": len(h), "target": meta.get("target", ""),
        })
    out.sort(key=lambda x: x["created"], reverse=True)
    return out


def delete_batches(batches: list[str]) -> dict:
    batches = [b for b in batches if BATCH.match(b)]
    removed, freed = 0, 0
    for day_dir in AUDIO.iterdir():
        if not day_dir.is_dir():
            continue
        for b in batches:
            for p in day_dir.glob(f"{b}_*"):
                if NAME.match(p.name) and "_sample" not in p.name and p.is_file():
                    freed += p.stat().st_size
                    p.unlink(missing_ok=True)
                    removed += 1
        try:
            if not any(day_dir.iterdir()):
                day_dir.rmdir()
        except OSError:
            pass
    if batches:
        with db() as con:
            con.executemany("DELETE FROM history WHERE batch=?", [(b,) for b in batches])
    return {"groups": len(batches), "files": removed, "freed": freed}


def purge_previews() -> None:
    """Older versions wrote every 'Nghe thử' into data/audio. Previews now live in data/samples and
    data/tmp, so whatever is left here from them is removed."""
    try:
        old = [g["batch"] for g in list_groups() if g["kind"] == "preview"]
        if old:
            delete_batches(old)
    except Exception:  # noqa: BLE001  (never block startup)
        pass


@router.get("/files")
def files():
    groups = list_groups()
    totals: dict[str, dict] = {}
    for g in groups:
        t = totals.setdefault(g["kind"], {"label": g["kind_label"], "count": 0, "size": 0})
        t["count"] += 1
        t["size"] += g["size"]
    return {"groups": groups, "totals": totals, "size": sum(g["size"] for g in groups), "folder": str(AUDIO),
            "samples": samples.stats()}


@router.post("/files/clear-samples")
def files_clear_samples():
    return samples.clear_voice_samples()


@router.post("/files/open-folder")
def open_folder():
    import os
    import subprocess
    if os.name == "nt":
        subprocess.Popen(["explorer", str(AUDIO)])
    else:
        subprocess.Popen(["xdg-open", str(AUDIO)])
    return {"ok": True}


class DeleteIn(BaseModel):
    batches: list[str] = Field(min_length=1, max_length=5000)


@router.post("/files/delete")
def files_delete(p: DeleteIn):
    return delete_batches(p.batches)


class CleanupIn(BaseModel):
    days: int = Field(ge=0, le=3650)
    kinds: list[str] = ["dubbing", "slideshow", "tts", "preview"]


@router.post("/files/cleanup")
def files_cleanup(p: CleanupIn):
    if any(k not in KIND_LABEL for k in p.kinds):
        raise HTTPException(400, "Loại file không hợp lệ")
    cutoff = datetime.now() - timedelta(days=p.days)
    old = [g["batch"] for g in list_groups() if g["kind"] in p.kinds and datetime.fromisoformat(g["created"]) < cutoff]
    return delete_batches(old) if old else {"groups": 0, "files": 0, "freed": 0}


purge_previews()

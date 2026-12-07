"""Voice samples live apart from the user's outputs.

data/samples/voices/<provider>/<voice>__<hash>.mp3   one short sample sentence per voice (+settings),
                                                       made once and replayed for every "Nghe thử giọng"
data/samples/my/<id>.mp3                              samples of "Giọng của tôi" (Voice Design / Remix)
data/tmp/<id>.mp3                                     "Nghe thử" of the user's own text; removed after an hour
"""
import hashlib
import json
import re
import shutil
import time
import uuid

from store import AUDIO, DATA, db

SAMPLES = DATA / "samples"
VOICES = SAMPLES / "voices"
MY = SAMPLES / "my"
TMP = DATA / "tmp"
for _d in (VOICES, MY, TMP):
    _d.mkdir(parents=True, exist_ok=True)

VERSION = 2            # bump when voice prompts change so old samples are remade
TMP_TTL = 3600


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-")[:80] or "voice"


def voice_sample_path(voice_id: str, settings: dict):
    """Cache path for a voice's sample with these settings (text, speed, pitch, volume, style, model)."""
    prov, _, name = voice_id.partition(":")
    h = hashlib.sha1(json.dumps({**settings, "v": VERSION, "id": voice_id}, sort_keys=True,
                                ensure_ascii=False).encode()).hexdigest()[:10]
    d = VOICES / _safe(prov)
    d.mkdir(exist_ok=True)
    rel = f"voices/{_safe(prov)}/{_safe(name)}__{h}.mp3"
    return SAMPLES / rel, f"/samples/{rel}"


def tmp_file(ext: str):
    """A throw-away file for a one-off preview; old ones are swept on each call."""
    cutoff = time.time() - TMP_TTL
    for p in TMP.iterdir():
        try:
            if p.is_file() and p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass
    name = f"{uuid.uuid4().hex[:12]}.{ext}"
    return TMP / name, f"/tmp-audio/{name}"


def my_sample_rel(vid: str) -> str:
    return f"my/{_safe(vid)}.mp3"


def stats() -> dict:
    files = [p for p in VOICES.rglob("*.mp3")]
    return {"count": len(files), "size": sum(p.stat().st_size for p in files), "folder": str(SAMPLES)}


def clear_voice_samples() -> dict:
    s = stats()
    shutil.rmtree(VOICES, ignore_errors=True)
    VOICES.mkdir(parents=True, exist_ok=True)
    for p in TMP.iterdir():
        p.unlink(missing_ok=True)
    return {"files": s["count"], "freed": s["size"]}


def migrate() -> None:
    """Move 'Giọng của tôi' samples out of data/audio (older versions kept them there)."""
    try:
        con = db()
        rows = con.execute("SELECT id, sample FROM my_voices WHERE sample != '' AND sample NOT LIKE 'my/%'").fetchall()
        for r in rows:
            src = AUDIO / r["sample"]
            rel = my_sample_rel(r["id"])
            if src.is_file():
                shutil.move(str(src), SAMPLES / rel)
            with con:
                con.execute("UPDATE my_voices SET sample=? WHERE id=?", (rel if (SAMPLES / rel).is_file() else "", r["id"]))
    except Exception:  # noqa: BLE001  (never block startup)
        pass


migrate()

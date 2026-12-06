"""Google Cloud Text-to-Speech (optional). Needs GOOGLE_TTS_API_KEY (an API key with the
Cloud Text-to-Speech API enabled). Returns MP3."""
import base64
import os
import re

import httpx

URL = "https://texttospeech.googleapis.com/v1"
CHUNK = 1400  # API limit is 5000 bytes; Vietnamese is ~2-3 bytes per char
_cache: list[dict] | None = None

TIERS = [("Chirp3-HD", 5), ("Chirp-HD", 5), ("Studio", 5), ("Neural2", 4), ("Wavenet", 3), ("Standard", 2)]


def enabled() -> bool:
    return bool(os.getenv("GOOGLE_TTS_API_KEY"))


def _key() -> dict:
    return {"key": os.environ["GOOGLE_TTS_API_KEY"]}


async def list_voices() -> list[dict]:
    global _cache
    if not enabled():
        return []
    if _cache is None:
        try:
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.get(f"{URL}/voices", params=_key())
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001  (bad key / API off: just show no Google voices)
            print("Google Cloud TTS voices error:", e)
            return []
        out = []
        for v in r.json().get("voices", []):
            name = v["name"]
            tier, stars = next(((t, s) for t, s in TIERS if t in name), ("", 3))
            if not tier:
                continue  # skip exotic families (Polyglot, News…) to keep the list short
            locale = v["languageCodes"][0]
            out.append({"id": f"gcloud:{name}", "provider": "google", "name": name, "locale": locale,
                        "lang": locale.split("-")[0], "gender": v.get("ssmlGender", "").lower(),
                        "description": f"{tier}, {v.get('ssmlGender', '').capitalize()}", "stars": stars})
        _cache = out
    return _cache


def _chunks(text: str) -> list[str]:
    if len(text.encode()) <= 4800:
        return [text]
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?…\n])\s+", text):
        if len(cur) + len(s) + 1 > CHUNK and cur:
            out.append(cur)
            cur = ""
        cur = (cur + " " + s).strip()[:CHUNK]
    return out + ([cur] if cur else [])


async def synthesize(text: str, name: str, speed: float, pitch: int, volume: int) -> tuple[bytes, str]:
    if not enabled():
        raise RuntimeError("Chưa cấu hình GOOGLE_TTS_API_KEY trong backend/.env")
    locale = "-".join(name.split("-")[:2])
    cfg: dict = {"audioEncoding": "MP3", "sampleRateHertz": 24000}
    if "Chirp" not in name:  # Chirp voices reject pitch / rate
        cfg["speakingRate"] = max(0.25, min(4.0, speed))
        cfg["pitch"] = max(-20.0, min(20.0, pitch / 5))  # our slider is Hz-ish; API wants semitones
    if volume != 100:
        import math
        cfg["volumeGainDb"] = max(-96.0, min(16.0, 20 * math.log10(max(volume, 1) / 100)))
    out = bytearray()
    async with httpx.AsyncClient(timeout=120) as c:
        for chunk in _chunks(text):
            r = await c.post(f"{URL}/text:synthesize", params=_key(), json={
                "input": {"text": chunk}, "voice": {"languageCode": locale, "name": name}, "audioConfig": cfg})
            if r.status_code != 200:
                raise RuntimeError(f"Google Cloud TTS lỗi {r.status_code}: {r.text[:300]}")
            out.extend(base64.b64decode(r.json()["audioContent"]))
    return bytes(out), "mp3"

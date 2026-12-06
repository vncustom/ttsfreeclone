"""OpenAI TTS (optional). Needs OPENAI_API_KEY. Returns MP3."""
import os
import re

import httpx

VOICES = {
    "alloy": "Neutral, balanced", "ash": "Clear, confident", "ballad": "Warm, expressive, storytelling",
    "coral": "Warm, friendly, natural", "echo": "Strong, deep, confident", "fable": "Expressive, British",
    "nova": "Bright, energetic", "onyx": "Warm, authoritative, deep", "sage": "Calm, thoughtful",
    "shimmer": "Soft, gentle", "verse": "Natural, conversational", "marin": "Natural, clear", "cedar": "Natural, warm",
}
CHUNK = 3500  # API limit is 4096 characters


def enabled() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))


def list_voices() -> list[dict]:
    if not enabled():
        return []
    return [{"id": f"openai:{n}", "provider": "openai", "name": f"{n.capitalize()} OpenAI (Multi Lang)",
             "locale": "*", "lang": "*", "gender": "", "description": d, "stars": 4} for n, d in VOICES.items()]


def _chunks(text: str) -> list[str]:
    if len(text) <= CHUNK:
        return [text]
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?…\n])\s+", text):
        if len(cur) + len(s) + 1 > CHUNK and cur:
            out.append(cur)
            cur = ""
        cur = (cur + " " + s).strip()[:CHUNK]
    return out + ([cur] if cur else [])


async def synthesize(text: str, voice: str, speed: float, style: str = "") -> tuple[bytes, str]:
    if not enabled():
        raise RuntimeError("Chưa cấu hình OPENAI_API_KEY trong backend/.env")
    model = os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
    out = bytearray()
    async with httpx.AsyncClient(timeout=180) as c:
        for chunk in _chunks(text):
            body = {"model": model, "voice": voice, "input": chunk, "response_format": "mp3",
                    "speed": max(0.25, min(4.0, speed))}
            if style and model.startswith("gpt-4o"):
                body["instructions"] = style
            r = await c.post("https://api.openai.com/v1/audio/speech", json=body,
                             headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
            if r.status_code != 200:
                raise RuntimeError(f"OpenAI lỗi {r.status_code}: {r.text[:300]}")
            out.extend(r.content)
    return bytes(out), "mp3"

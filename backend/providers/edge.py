"""Microsoft Edge neural voices (same voices as Azure Neural), free, no key."""
import asyncio

import edge_tts

_voices_cache: list[dict] | None = None


async def list_voices() -> list[dict]:
    global _voices_cache
    if _voices_cache is None:
        raw = await edge_tts.list_voices()
        out = []
        for v in raw:
            tags = v.get("VoiceTag", {}) or {}
            desc = ", ".join((tags.get("VoicePersonalities") or [])[:3])
            short = v["ShortName"]  # vi-VN-HoaiMyNeural
            name = short.split("-", 2)[-1].replace("Neural", "")
            out.append({
                "id": f"edge:{short}",
                "provider": "azure",
                "name": f"{name} (Natural)",
                "locale": v["Locale"],
                "lang": v["Locale"].split("-")[0],
                "gender": v.get("Gender", ""),
                "description": desc or v.get("Gender", ""),
                "stars": 4,
            })
        _voices_cache = out
    return _voices_cache


def _pct(x: float) -> str:
    x = round(x)
    return f"+{x}%" if x >= 0 else f"{x}%"


async def synthesize(text: str, voice: str, speed: float, pitch: int, volume: int) -> tuple[bytes, str]:
    """Return (audio bytes, extension). Edge sometimes drops a connection or briefly rate-limits
    bursts of requests: retry with a growing pause (about 30 s in all) before giving up."""
    timeout = 30 + len(text) / 50  # long texts need more time
    last: Exception | None = None
    for attempt in range(6):
        try:
            return await asyncio.wait_for(_synth(text, voice, speed, pitch, volume), timeout)
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < 5:
                await asyncio.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Edge TTS lỗi hoặc quá thời gian: {last!r}")


async def _synth(text: str, voice: str, speed: float, pitch: int, volume: int) -> tuple[bytes, str]:
    comm = edge_tts.Communicate(
        text,
        voice,
        rate=_pct((speed - 1) * 100),
        volume=_pct(volume - 100),
        pitch=f"+{pitch}Hz" if pitch >= 0 else f"{pitch}Hz",
    )
    buf = bytearray()
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            buf.extend(chunk["data"])
    if not buf:
        raise RuntimeError("Edge TTS không trả về audio")
    return bytes(buf), "mp3"

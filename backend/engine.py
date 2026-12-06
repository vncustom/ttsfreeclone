"""One entry point for every provider, returning PCM so tools can mix and place audio."""
import asyncio
from typing import Awaitable, Callable, TypeVar

import numpy as np
from pydantic import BaseModel, Field

import audio
from providers import edge, gemini, google_cloud, openai_tts


class VoiceCfg(BaseModel):
    voice_id: str
    voice_name: str = ""
    speed: float = Field(1.0, ge=0.5, le=2.0)
    pitch: int = Field(0, ge=-50, le=50)
    volume: int = Field(100, ge=0, le=200)
    style: str = ""
    model: str = ""


def provider_of(voice_id: str) -> str:
    return voice_id.partition(":")[0]


def is_gemini(voice_id: str) -> bool:
    return provider_of(voice_id) in ("gemini", "gemini-vi", "gemini-my")


async def synth_pcm(v: VoiceCfg, text: str, speed: float | None = None, pitch: int | None = None,
                    volume: int | None = None) -> np.ndarray:
    """Synthesize text with a voice; optional overrides (e.g. from SSML or SRT fitting)."""
    speed = v.speed if speed is None else speed
    pitch = v.pitch if pitch is None else pitch
    volume = v.volume if volume is None else volume
    prov, _, name = v.voice_id.partition(":")
    if prov == "edge":
        mp3, _ = await edge.synthesize(text, name, max(0.5, min(3.0, speed)), pitch, 100)
        pcm = audio.decode_mp3(mp3)
    elif prov in ("gemini", "gemini-vi", "gemini-my"):
        pcm = audio.from_bytes(await gemini.synthesize_pcm(text, v.voice_id, speed, v.style, v.model))
    elif prov == "gcloud":
        mp3, _ = await google_cloud.synthesize(text, name, speed, pitch, 100)
        pcm = audio.decode_mp3(mp3)
    elif prov == "openai":
        mp3, _ = await openai_tts.synthesize(text, name, speed, v.style)
        pcm = audio.decode_mp3(mp3)
    else:
        raise RuntimeError(f"Nhà cung cấp không hỗ trợ: {prov}")
    return audio.gain(audio.trim_silence(pcm), volume)


T = TypeVar("T")


async def run_limited(fns: list[Callable[[], Awaitable[T]]], limit: int,
                      on_done: Callable[[], None] | None = None) -> list[T]:
    """Run coroutine factories with a concurrency limit, keeping order."""
    sem = asyncio.Semaphore(limit)

    async def one(f):
        async with sem:
            r = await f()
        if on_done:
            on_done()
        return r

    return await asyncio.gather(*(one(f) for f in fns))


def concurrency_for(voice_ids: list[str]) -> int:
    # Gemini free tier has tight per-minute limits
    return 2 if any(is_gemini(v) for v in voice_ids) else 4

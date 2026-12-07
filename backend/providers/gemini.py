"""Google Gemini TTS via REST. Needs GEMINI_API_KEY. Returns MP3 (24 kHz mono)."""
import asyncio
import base64
import io
import math
import os
import re
import wave
from array import array
import time

import httpx

import audio
import store

MODELS = [
    {"id": "gemini-3.8-flash-tts", "name": "Gemini 3.8 Flash"},
    {"id": "gemini-3.8-flash-lite-tts", "name": "Gemini 3.8 Flash Lite"},
    {"id": "gemini-2.5-flash-preview-tts", "name": "Gemini 2.5 Flash"},
]

# name -> style description (from Google's docs)
VOICES = {
    "Zephyr": "Bright, Higher pitch", "Puck": "Upbeat, Middle pitch", "Charon": "Informative, Lower pitch",
    "Kore": "Firm, Middle pitch", "Fenrir": "Excitable, Lower-middle pitch", "Leda": "Youthful, Higher pitch",
    "Orus": "Firm, Lower-middle pitch", "Aoede": "Breezy, Middle pitch", "Callirrhoe": "Easy-going, Middle pitch",
    "Autonoe": "Bright, Middle pitch", "Enceladus": "Breathy, Lower pitch", "Iapetus": "Clear, Lower-middle pitch",
    "Umbriel": "Easy-going, Lower-middle pitch", "Algieba": "Smooth, Lower pitch", "Despina": "Smooth, Middle pitch",
    "Erinome": "Clear, Middle pitch", "Algenib": "Gravelly, Lower pitch", "Rasalgethi": "Informative, Middle pitch",
    "Laomedeia": "Upbeat, Higher pitch", "Achernar": "Soft, Higher pitch", "Alnilam": "Firm, Lower-middle pitch",
    "Schedar": "Even, Lower-middle pitch", "Gacrux": "Mature, Middle pitch", "Pulcherrima": "Forward, Middle pitch",
    "Achird": "Friendly, Lower-middle pitch", "Zubenelgenubi": "Casual, Lower-middle pitch",
    "Vindemiatrix": "Gentle, Middle pitch", "Sadachbia": "Lively, Lower pitch",
    "Sadaltager": "Knowledgeable, Middle pitch", "Sulafat": "Warm, Middle pitch",
}

# Vietnamese personas: a base voice + a style prompt (key -> name, base voice, description, prompt)
PERSONAS_VI = {
    "nu-nam-kechuyen": ("Nữ miền Nam · Kể chuyện", "Sulafat", "Miền Nam, mềm mại, ấm áp, truyền cảm",
                        "Southern Vietnamese female voice (Saigon accent): soft, warm and expressive, like a storyteller"),
    "nam-nam-kechuyen": ("Nam miền Nam · Kể chuyện", "Algieba", "Miền Nam, ấm áp, cuốn hút, giọng trầm",
                         "Southern Vietnamese male voice (Saigon accent): deep, warm and captivating, like a storyteller"),
    "nu-bac-tintuc": ("Nữ miền Bắc · Tin tức", "Kore", "Miền Bắc, rõ ràng, chuẩn mực",
                      "Northern Vietnamese female voice (Hanoi accent): clear and polished, like a news anchor"),
    "nam-bac-thuyetminh": ("Nam miền Bắc · Thuyết minh", "Charon", "Miền Bắc, chắc chắn, phim tài liệu",
                           "Northern Vietnamese male voice (Hanoi accent): firm and deep, like a documentary narrator"),
    "nam-trung-thuyetminh": ("Nam miền Trung · Thuyết minh", "Orus", "Miền Trung, chắc chắn, giọng trầm",
                             "Central Vietnamese male voice: firm and clear, like a documentary narrator"),
    "nu-hue": ("Nữ Huế · Dịu dàng", "Vindemiatrix", "Giọng Huế, nhẹ nhàng, dịu dàng",
               "Female voice with a Hue accent: light, gentle and unhurried"),
    "nu-troly": ("Nữ trẻ · Trợ lý", "Leda", "Trẻ trung, thân thiện, giọng cao",
                 "Young Vietnamese female voice: friendly and cheerful, like a virtual assistant"),
    "nam-daotao": ("Nam · Đào tạo", "Iapetus", "Mạch lạc, năng động, giọng trầm",
                   "Vietnamese male voice: articulate, energetic and clear, like a corporate trainer"),
    "nu-quangcao": ("Nữ · Quảng cáo", "Laomedeia", "Năng lượng, hào hứng, lồng tiếng quảng cáo",
                    "Energetic, excited Vietnamese female voice, like a commercial voice-over"),
    "nam-review": ("Nam · Review phim", "Fenrir", "Lôi cuốn, kịch tính, review phim",
                   "Captivating Vietnamese male voice, a little dramatic, like a movie-review channel host"),
}
# Style notes are written in English on purpose: notes in the same language as the text are
# easily mistaken for words to speak.

CHUNK = 1500  # chars per request


def enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


def default_model() -> str:
    return os.getenv("GEMINI_TTS_MODEL") or MODELS[0]["id"]


def list_voices() -> list[dict]:
    if not enabled():
        return []
    out = [{
        "id": f"gemini-vi:{k}", "provider": "gemini", "name": f"{n} (Gemini)",
        "locale": "vi-VN", "lang": "vi", "gender": "", "description": d, "stars": 5,
    } for k, (n, _, d, _) in PERSONAS_VI.items()]
    out += [{
        "id": f"gemini:{n}", "provider": "gemini", "name": f"{n} Gemini (Multi Lang)",
        "locale": "*", "lang": "*", "gender": "", "description": d, "stars": 5,
    } for n, d in VOICES.items()]
    return my_voice_entries() + out


KIND_LABEL = {"design": "Thiết kế", "remix": "Remix", "style": "Remix phong cách"}


def my_voice_entries() -> list[dict]:
    return [{
        "id": f"gemini-my:{v['id']}", "provider": "gemini", "mine": True, "kind": v["kind"],
        "name": f"{v['name']} ({KIND_LABEL.get(v['kind'], v['kind'])})",
        "locale": v["lang"] or "*", "lang": (v["lang"] or "*").split("-")[0] if v["lang"] else "*",
        "gender": "", "description": (v["prompt"] or "")[:120], "stars": 5,
    } for v in store.my_voices()]


def resolve(kind: str, key: str, style: str) -> tuple[str, str]:
    """Map a voice id to (voice to send, style prompt). Stored voices are 'voice_...' ids."""
    if kind == "gemini-vi":
        p = PERSONAS_VI.get(key)
        if not p:
            raise RuntimeError(f"Không có giọng persona: {key}")
        return p[1], (p[3] + (". " + style if style.strip() else ""))
    if kind == "gemini-my":
        v = store.my_voice(key)
        if not v:
            raise RuntimeError("Giọng của bạn không còn tồn tại")
        fixed = v["style"] or ""
        return v["voice_ref"], ". ".join(s for s in (fixed, style.strip()) if s)
    return key, style


# ---------------------------------------------------------------- stored voices (Voice Design / Remix)
API = "https://generativelanguage.googleapis.com/v1beta"


class RemixNotAllowed(RuntimeError):
    pass


def _headers() -> dict:
    return {"x-goog-api-key": os.getenv("GEMINI_API_KEY", "")}


async def create_voice(prompt: str, name: str = "", language_code: str = "", gender: str = "",
                       base_voice: str = "", model: str = "") -> dict:
    """POST /v1beta/voices (type prompted). With base_voice it is a remix. Returns the API voice."""
    if not enabled():
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY trong backend/.env")
    voice: dict = {"type": "prompted", "prompted": {"input": prompt}}
    if base_voice:
        voice["prompted"]["base_voice"] = base_voice
    if name:
        voice["display_name"] = name
    if language_code:
        voice["language_code"] = language_code
    if gender:
        voice["gender"] = gender
    if model and model.startswith("gemini-3.8"):
        voice["model"] = model
    async with httpx.AsyncClient(timeout=180) as c:
        r = await c.post(f"{API}/voices", json={"store": True, "voice": voice}, headers=_headers())
    if r.status_code == 403 and base_voice:
        raise RemixNotAllowed(r.json().get("error", {}).get("message", r.text[:200]))
    if r.status_code == 400 and "safety" in r.text.lower():
        raise RuntimeError("Google từ chối mô tả này theo chính sách an toàn. Thường gặp khi mô tả giọng trẻ em, "
                           "giọng giống người thật/người nổi tiếng hoặc nội dung nhạy cảm. Hãy sửa mô tả rồi thử lại.")
    if r.status_code == 429:
        per_day = "PerDay" in r.text
        raise RuntimeError("Đã hết lượt tạo giọng miễn phí hôm nay, thử lại vào ngày mai." if per_day
                           else "Gemini báo quá nhiều yêu cầu (429). Đợi một phút rồi thử lại.")
    if r.status_code != 200:
        raise RuntimeError(f"Gemini lỗi {r.status_code}: {r.text[:300]}")
    return r.json()


async def delete_voice(voice_ref: str) -> None:
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.delete(f"{API}/voices/{voice_ref}", headers=_headers())
    if r.status_code not in (200, 204, 404):
        raise RuntimeError(f"Không xoá được giọng trên Gemini ({r.status_code}): {r.text[:200]}")


def decode_audio_part(mime: str, data: bytes) -> bytes:
    """Gemini returns raw PCM for prebuilt voices and WAV for stored ones: normalise to 24 kHz PCM."""
    if data[:4] == b"RIFF" or "wav" in (mime or ""):
        with wave.open(io.BytesIO(data)) as w:
            rate, ch = w.getframerate(), w.getnchannels()
            pcm = w.readframes(w.getnframes())
        a = audio.from_bytes(pcm)
        if ch > 1:
            a = a.reshape(-1, ch).mean(axis=1).astype("int16")
        if rate != audio.RATE:
            import numpy as np
            x = np.arange(0, len(a), rate / audio.RATE)
            a = np.interp(x, np.arange(len(a)), a).astype("int16")
        return a.tobytes()
    m = re.search(r"rate=(\d+)", mime or "")
    if m and int(m.group(1)) != audio.RATE:
        import numpy as np
        a = audio.from_bytes(data)
        rate = int(m.group(1))
        x = np.arange(0, len(a), rate / audio.RATE)
        return np.interp(x, np.arange(len(a)), a).astype("int16").tobytes()
    return data


def _speed_hint(speed: float) -> str:
    if speed >= 1.3:
        return "fast"
    if speed <= 0.8:
        return "slow"
    return ""


def split_text(text: str, size: int = CHUNK) -> list[str]:
    """Split on sentence ends so each request stays short."""
    if len(text) <= size:
        return [text]
    sentences = re.split(r"(?<=[.!?。！？…\n])\s+", text)
    chunks, cur = [], ""
    for s in sentences:
        while len(s) > size:  # very long sentence: hard cut
            chunks.append(s[:size])
            s = s[size:]
        if len(cur) + len(s) + 1 > size and cur:
            chunks.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        chunks.append(cur)
    return chunks


def build_prompt(text: str, style: str, pace: str = "", lines: bool = False) -> str:
    """Keep notes clearly apart from the words to speak; otherwise Gemini reads the notes aloud."""
    notes = []
    if style:
        notes.append(f"Voice and style: {style}")
    if pace:
        notes.append(f"Pace: speak {pace}.")
    if lines:
        notes.append("Each line of the transcript is a separate subtitle. "
                     "Pause for about one second after every line.")
    if not notes:
        return text
    return ("### DIRECTOR'S NOTES\n"
            "These notes only describe how to perform. Never say any of them aloud.\n"
            + "\n".join(notes) + "\n\n"
            "#### TRANSCRIPT\n"
            "Speak exactly the following text and nothing else:\n\n"
            f"{text}")


def _looks_leaked(text: str, pcm: bytes, pace: str) -> bool:
    """Audio far longer than the text needs usually means the notes were read aloud too."""
    if sum(ord(ch) > 0x2E80 for ch in text) > len(text) * 0.3:   # CJK etc.: chars/second differ a lot
        return False
    secs = len(pcm) / 2 / 24000
    expect = len(text) / 14 * (1.5 if pace == "slow" else 1)
    return secs > expect * 2 + 3


def clean_tail(pcm: bytes, rate: int = 24000) -> bytes:
    """Remove the loud noise burst Gemini sometimes appends after the last word,
    trim trailing silence and fade out."""
    s = array("h")
    s.frombytes(pcm[: len(pcm) // 2 * 2])
    n = len(s)
    if not n:
        return pcm
    win = rate // 50  # 20 ms
    wins = []
    for i in range(0, n, win):
        seg = s[i:i + win]
        rms = math.sqrt(sum(x * x for x in seg) / len(seg))
        wins.append((i, rms, max(abs(x) for x in seg) >= 32000))
    quiet = 150
    # Look in the last 1 s for a silence gap (>= 60 ms) followed by a burst (clipping or very loud).
    lookback = max(0, len(wins) - 50)
    cut = None
    k = len(wins) - 1
    while k >= lookback:
        if wins[k][1] < quiet:
            j = k
            while j >= lookback and wins[j][1] < quiet:
                j -= 1
            gap = k - j
            after = wins[k + 1:]
            # the burst is short (< 400 ms); a real last word would be longer and not clip
            if gap >= 3 and after and len(after) <= 20 and any(c or r > 12000 for _, r, c in after):
                cut = wins[j + 1][0]
                break
            k = j
        else:
            k -= 1
    if cut is not None:
        s = s[:cut]
    # trim trailing silence, keep 250 ms
    end = len(s)
    while end > win and math.sqrt(sum(x * x for x in s[end - win:end]) / win) < quiet:
        end -= win
    s = s[:end]
    fade = min(len(s), rate // 50)
    for i in range(fade):
        s[len(s) - fade + i] = int(s[len(s) - fade + i] * (1 - i / fade))
    s.extend([0] * (rate // 4))
    return s.tobytes()


async def _pcm(client: httpx.AsyncClient, prompt: str, voice: str, model: str) -> bytes:
    if voice.startswith("voice_"):  # stored (designed / remixed) voice
        voice_cfg = {"voice": voice}
        if not model.startswith("gemini-3.8"):
            model = "gemini-3.8-flash-tts"  # only 3.8 models can speak stored voices
    else:
        voice_cfg = {"prebuiltVoiceConfig": {"voiceName": voice}}
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": voice_cfg}},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    for attempt in range(4):
        r = await client.post(url, json=body, headers={"x-goog-api-key": os.getenv("GEMINI_API_KEY", "")})
        if r.status_code == 429 and "PerDay" in r.text:
            m = re.search(r'"retryDelay":\s*"(\d+)', r.text)  # seconds until Google resets the quota
            _exhausted[model] = time.time() + (int(m.group(1)) if m else 3600)
            raise DailyQuota(model)  # waiting won't help; caller may switch model
        if r.status_code not in (429, 500, 503) or attempt == 3:
            break
        # per-minute quota or overload: wait as Google suggests (retryDelay "17s"), else back off
        m = re.search(r'"retryDelay":\s*"(\d+)', r.text)
        await asyncio.sleep(min(60, int(m.group(1)) + 1) if m else 5 * (attempt + 1))
    if r.status_code == 429:
        raise RuntimeError("Gemini báo hết hạn mức (429). Đợi một lúc hoặc đổi sang model khác.")
    if r.status_code != 200:
        raise RuntimeError(f"Gemini lỗi {r.status_code}: {r.text[:300]}")
    data = r.json()
    try:
        part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
        raw = decode_audio_part(part.get("mimeType", ""), base64.b64decode(part["data"]))
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Gemini không trả về audio: {str(data)[:300]}") from e
    return clean_tail(raw)


async def synthesize(text: str, voice_id: str, speed: float, style: str = "", model: str = "",
                     volume: int = 100) -> tuple[bytes, str]:
    pcm = await synthesize_pcm(text, voice_id, speed, style, model)
    return audio.to_mp3(audio.gain(audio.from_bytes(pcm), volume)), "mp3"


async def synthesize_pcm(text: str, voice_id: str, speed: float, style: str = "", model: str = "") -> bytes:
    """Raw 24 kHz mono 16-bit PCM."""
    if not enabled():
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY trong backend/.env")
    kind, _, key = voice_id.partition(":")
    voice, style = resolve(kind, key, style.strip())
    pace = _speed_hint(speed)
    pcm = bytearray()  # clean_tail already ends each chunk with 0.25 s of silence
    async with httpx.AsyncClient(timeout=180) as c:
        for chunk in split_text(text):
            pcm.extend(await _speak(c, chunk, voice, style, pace, model or default_model()))
    return bytes(pcm)


async def _speak(c: httpx.AsyncClient, text: str, voice: str, style: str, pace: str, model: str,
                 lines: bool = False) -> bytes:
    prompt = build_prompt(text, style, pace, lines)
    pcm = await _with_fallback(c, prompt, voice, model)
    if prompt != text and _looks_leaked(text, pcm, pace):
        pcm = await _with_fallback(c, prompt, voice, model)   # one retry; the model is not deterministic
    return pcm


MAX_LINES = 40   # lines per request when reading subtitles in a batch


async def synthesize_lines(lines: list[str], voice_id: str, speed: float, style: str = "", model: str = "",
                           on_request=None) -> list[bytes]:
    """Speak many short lines with as few requests as possible: lines are sent together
    (up to CHUNK chars), read with a pause between them, and the audio is cut at those pauses."""
    if not enabled():
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY trong backend/.env")
    kind, _, key = voice_id.partition(":")
    voice, style = resolve(kind, key, style.strip())
    pace = _speed_hint(speed)
    groups, cur, size = [], [], 0
    for i, t in enumerate(lines):
        t = " ".join(t.split())
        if cur and (size + len(t) > CHUNK or len(cur) >= MAX_LINES):
            groups.append(cur)
            cur, size = [], 0
        cur.append((i, t))
        size += len(t) + 1
    if cur:
        groups.append(cur)
    out: list[bytes] = [b""] * len(lines)
    async with httpx.AsyncClient(timeout=240) as c:
        for g in groups:
            texts = [t for _, t in g]
            raw = await _speak(c, "\n".join(texts), voice, style, pace, model or default_model(), lines=len(g) > 1)
            parts = audio.split_at_pauses(audio.from_bytes(raw), [len(t) for t in texts])
            for (i, _), p in zip(g, parts):
                out[i] = p.tobytes()
            if on_request:
                on_request(len(g))
    return out


class DailyQuota(RuntimeError):
    def __init__(self, model: str):
        super().__init__(model)
        self.model = model


_exhausted: dict[str, float] = {}  # model -> unix time its free daily quota resets


def _usable(model: str) -> bool:
    return time.time() >= _exhausted.get(model, 0)


async def _with_fallback(c: httpx.AsyncClient, prompt: str, voice: str, model: str) -> bytes:
    """Use the chosen model; if its daily free quota is gone, move on to the next model that still has quota."""
    order = [model] + [m["id"] for m in MODELS if m["id"] != model]
    if voice.startswith("voice_"):
        order = [m for m in order if m.startswith("gemini-3.8")]
    tried = []
    for m in order:
        if not _usable(m):
            tried.append(m)
            continue
        try:
            return await _pcm(c, prompt, voice, m)
        except DailyQuota:
            tried.append(m)
    names = ", ".join(next((x["name"] for x in MODELS if x["id"] == m), m) for m in tried)
    raise RuntimeError(f"Đã hết lượt miễn phí hôm nay của: {names}. Gemini miễn phí giới hạn số lần gọi mỗi ngày "
                       "cho từng model; hãy đợi sang ngày mới (giờ Mỹ) hoặc dùng giọng Azure.")


def quota_status() -> dict:
    """model id -> seconds until its daily quota resets (0 = usable)."""
    return {m["id"]: max(0, int(_exhausted.get(m["id"], 0) - time.time())) for m in MODELS}

"""Voice Design, Voice Remix and "my voices" management (Gemini stored voices)."""
import base64
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import audio
import samples
import store
from providers import edge, gemini

router = APIRouter(prefix="/api")

SAMPLE_TEXT = {
    "vi": "Xin chào, đây là giọng đọc mới của tôi. Rất vui được đồng hành cùng bạn.",
    "en": "Hello, this is my new voice. It's great to be working with you.",
}


def _entry(v: dict) -> dict:
    return {**v, "voice_id": f"gemini-my:{v['id']}",
            "sample_url": f"/samples/{v['sample']}" if v.get("sample") else None}


@router.get("/my-voices")
def list_my_voices():
    return [_entry(v) for v in store.my_voices()]


async def _locale(lang: str) -> str:
    if not lang or "-" in lang:
        return lang
    for v in await edge.list_voices():
        if v["lang"] == lang:
            return v["locale"]
    return lang


def _save_sample(pcm_bytes: bytes, vid: str) -> str:
    """Write data/samples/my/<vid>.mp3; returns its path relative to data/samples."""
    rel = samples.my_sample_rel(vid)
    (samples.SAMPLES / rel).write_bytes(audio.to_mp3(audio.from_bytes(pcm_bytes)))
    return rel


def _insert(**v) -> dict:
    v.setdefault("created", datetime.now().isoformat(timespec="seconds"))
    cols = ["id", "kind", "name", "lang", "voice_ref", "base_voice", "prompt", "style", "sample", "created", "expire"]
    with store.db() as con:
        con.execute(f"INSERT INTO my_voices({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                    [v.get(c, "") for c in cols])
    return _entry(store.my_voice(v["id"]))


def _api_sample(api_voice: dict) -> bytes | None:
    s = api_voice.get("sample_audio") or api_voice.get("sampleAudio")
    if not s or not s.get("data"):
        return None
    return gemini.decode_audio_part(s.get("mime_type") or s.get("mimeType") or "", base64.b64decode(s["data"]))


# ---------------------------------------------------------------- design
class DesignIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    prompt: str = Field(min_length=20, max_length=1500)
    lang: str = "vi"
    gender: str = ""  # male | female | ""
    model: str = ""


@router.post("/voices/design")
async def design(p: DesignIn):
    locale = await _locale(p.lang)
    try:
        v = await gemini.create_voice(p.prompt, p.name, locale, p.gender, model=p.model)
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    ref = v.get("id") or v.get("name", "").split("/")[-1]
    pcm = _api_sample(v)
    sample = _save_sample(pcm, ref) if pcm else ""
    return _insert(id=ref, kind="design", name=p.name, lang=locale, voice_ref=ref, prompt=p.prompt,
                   sample=sample, expire=v.get("expire_time") or v.get("expireTime") or "")


# ---------------------------------------------------------------- remix
class RemixIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    base_voice_id: str            # app voice id: gemini:Puck | gemini-vi:... | gemini-my:...
    change: str = Field(min_length=5, max_length=1000)
    lang: str = "vi"
    allow_fallback: bool = True


def _base(base_voice_id: str) -> tuple[str, str, str]:
    """-> (voice ref for the API, style already attached to the base, label)."""
    kind, _, key = base_voice_id.partition(":")
    if kind == "gemini":
        return key, "", key
    if kind == "gemini-vi":
        p = gemini.PERSONAS_VI.get(key)
        if not p:
            raise HTTPException(400, "Không có giọng gốc này")
        return p[1], p[3], p[0]
    if kind == "gemini-my":
        v = store.my_voice(key)
        if not v:
            raise HTTPException(400, "Không có giọng gốc này")
        return v["voice_ref"], v["style"] or "", v["name"]
    raise HTTPException(400, "Chỉ remix được giọng Gemini")


@router.post("/voices/remix")
async def remix(p: RemixIn):
    ref, base_style, label = _base(p.base_voice_id)
    locale = await _locale(p.lang)
    note = ""
    # A real API remix keeps the timbre and bakes the change in; only possible when the base has no
    # extra local style (otherwise that style would be lost) and the account is on a paid tier.
    if not base_style:
        try:
            v = await gemini.create_voice(p.change, p.name, locale, base_voice=ref)
            vid = v.get("id") or v.get("name", "").split("/")[-1]
            pcm = _api_sample(v)
            return {"mode": "api", "note": "", "voice": _insert(
                id=vid, kind="remix", name=p.name, lang=locale, voice_ref=vid, base_voice=label,
                prompt=p.change, sample=_save_sample(pcm, vid) if pcm else "",
                expire=v.get("expire_time") or v.get("expireTime") or "")}
        except gemini.RemixNotAllowed as e:
            if not p.allow_fallback:
                raise HTTPException(403, f"Google từ chối remix: {e}")
            note = "Tài khoản Gemini miễn phí chưa được remix thật (cần Paid Tier 1). Đã tạo bản remix phong cách: giữ giọng gốc và luôn kèm chỉ dẫn thay đổi khi đọc."
        except RuntimeError as e:
            raise HTTPException(502, str(e))
    else:
        note = "Giọng gốc đã có phong cách riêng, nên tạo bản remix phong cách (giọng gốc + chỉ dẫn thay đổi)."
    vid = "s_" + uuid.uuid4().hex[:10]
    style = ". ".join(s for s in (base_style, p.change) if s)
    entry = _insert(id=vid, kind="style", name=p.name, lang=locale, voice_ref=ref, base_voice=label,
                    prompt=p.change, style=style)
    try:
        pcm = await gemini.synthesize_pcm(SAMPLE_TEXT.get(p.lang, SAMPLE_TEXT["en"]), f"gemini-my:{vid}", 1.0)
        with store.db() as con:
            con.execute("UPDATE my_voices SET sample=? WHERE id=?", (_save_sample(pcm, vid), vid))
        entry = _entry(store.my_voice(vid))
    except Exception as e:  # noqa: BLE001  (voice is still usable; only the sample failed)
        note += f" (Chưa tạo được bản nghe mẫu: {e})"
    return {"mode": "style", "note": note, "voice": entry}


# ---------------------------------------------------------------- manage
class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.patch("/my-voices/{vid}")
def rename(vid: str, p: RenameIn):
    if not store.my_voice(vid):
        raise HTTPException(404)
    with store.db() as con:
        con.execute("UPDATE my_voices SET name=? WHERE id=?", (p.name, vid))
    return _entry(store.my_voice(vid))


@router.delete("/my-voices/{vid}")
async def delete(vid: str):
    v = store.my_voice(vid)
    if not v:
        raise HTTPException(404)
    if v["kind"] in ("design", "remix"):
        try:
            await gemini.delete_voice(v["voice_ref"])
        except RuntimeError as e:
            raise HTTPException(502, str(e))
    if v["sample"]:
        (samples.SAMPLES / v["sample"]).unlink(missing_ok=True)
    with store.db() as con:
        con.execute("DELETE FROM my_voices WHERE id=?", (vid,))
    return {"ok": True}

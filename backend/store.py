"""Audio files on disk + history in SQLite."""
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).parent
DATA = BASE / "data"
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
DB = DATA / "app.db"


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


with db() as _con:
    _con.execute("""CREATE TABLE IF NOT EXISTS history(
        id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, text TEXT, voice_id TEXT,
        voice_name TEXT, file TEXT, chars INTEGER, batch TEXT)""")
    _con.execute("CREATE TABLE IF NOT EXISTS favorites(voice_id TEXT PRIMARY KEY)")
    # kind: design (Gemini stored voice from a description) | remix (Gemini stored remix)
    #       | style (local: base voice + a fixed style prompt, used when API remix is not allowed)
    _con.execute("""CREATE TABLE IF NOT EXISTS my_voices(
        id TEXT PRIMARY KEY, kind TEXT, name TEXT, lang TEXT, voice_ref TEXT, base_voice TEXT,
        prompt TEXT, style TEXT, sample TEXT, created TEXT, expire TEXT)""")


def my_voices() -> list[dict]:
    return [dict(r) for r in db().execute("SELECT * FROM my_voices ORDER BY created DESC")]


def my_voice(vid: str) -> dict | None:
    r = db().execute("SELECT * FROM my_voices WHERE id=?", (vid,)).fetchone()
    return dict(r) if r else None


def new_batch() -> str:
    return uuid.uuid4().hex[:12]


def save_audio(data: bytes, ext: str, batch: str, index: int = 1, suffix: str = "") -> str:
    """Write a file under audio/<day>/ and return its path relative to AUDIO."""
    day = datetime.now().strftime("%Y%m%d")
    (AUDIO / day).mkdir(exist_ok=True)
    rel = f"{day}/{batch}_{index:03d}{suffix}.{ext}"
    (AUDIO / rel).write_bytes(data)
    return rel


def add_history(text: str, voice_id: str, voice_name: str, rel: str, batch: str) -> int:
    with db() as con:
        cur = con.execute(
            "INSERT INTO history(created,text,voice_id,voice_name,file,chars,batch) VALUES(?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), text, voice_id, voice_name, rel, len(text), batch))
        return cur.lastrowid

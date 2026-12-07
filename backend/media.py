"""FFmpeg helpers (decode any audio/video; later: build videos).

ffmpeg is found via FFMPEG_PATH in .env, the PATH, the user PATH in the registry (a shell
opened before installing does not see it yet) or the winget install folder.
"""
import functools
import glob
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _user_path_dirs() -> list[str]:
    if os.name != "nt":
        return []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return [os.path.expandvars(p) for p in winreg.QueryValueEx(k, "Path")[0].split(";") if p]
    except OSError:
        return []


@functools.cache
def find(tool: str = "ffmpeg") -> str | None:
    exe = tool + (".exe" if os.name == "nt" else "")
    env = os.getenv("FFMPEG_PATH")
    if env:
        p = Path(env)
        cand = p.with_name(exe) if p.is_file() else p / exe
        if cand.is_file():
            return str(cand)
    if w := shutil.which(tool):
        return w
    for d in _user_path_dirs():
        if (Path(d) / exe).is_file():
            return str(Path(d) / exe)
    hits = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\*FFmpeg*\*\bin\\" + exe))
    return hits[0] if hits else None


def require(tool: str = "ffmpeg") -> str:
    p = find(tool)
    if not p:
        raise RuntimeError("Chưa có ffmpeg. Cài bằng: winget install Gyan.FFmpeg (hoặc đặt FFMPEG_PATH trong backend/.env)")
    return p


def version() -> str | None:
    p = find()
    if not p:
        return None
    try:
        out = subprocess.run([p, "-hide_banner", "-version"], capture_output=True, text=True, timeout=10,
                             creationflags=_FLAGS).stdout
        return out.split("\n", 1)[0].replace("ffmpeg version ", "").split(" ")[0]
    except (OSError, subprocess.SubprocessError):
        return None


def probe(path: str) -> dict:
    """{'duration': seconds, 'has_audio': bool, 'has_video': bool, 'width', 'height'} via ffprobe."""
    import json
    r = subprocess.run([require("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
                       capture_output=True, creationflags=_FLAGS)
    if r.returncode != 0:
        raise RuntimeError("ffprobe không đọc được file")
    d = json.loads(r.stdout or b"{}")
    streams = d.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1), None)
    return {
        "duration": float(d.get("format", {}).get("duration") or 0),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "has_video": v is not None,
        "width": (v or {}).get("width"), "height": (v or {}).get("height"),
    }


def run(args: list[str], duration: float = 0, on_progress=None, cwd: str | None = None) -> None:
    """Run ffmpeg (blocking; call from a thread). on_progress(fraction 0..1)."""
    cmd = [require(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-progress", "pipe:1", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, creationflags=_FLAGS,
                         text=True, encoding="utf-8", errors="replace")
    import threading
    err: list[str] = []
    t = threading.Thread(target=lambda: err.extend(p.stderr), daemon=True)
    t.start()
    for line in p.stdout:
        if on_progress and duration and line.startswith("out_time_us="):
            try:
                on_progress(min(1.0, int(line.split("=")[1]) / 1e6 / duration))
            except ValueError:
                pass
    p.wait()
    t.join(2)
    if p.returncode != 0:
        msg = [ln.strip() for ln in err if ln.strip()]
        raise RuntimeError("ffmpeg lỗi: " + (msg[-1] if msg else f"mã {p.returncode}"))


def decode_audio(path: str, rate: int = 16000) -> np.ndarray:
    """Any audio/video file -> mono int16 PCM at `rate`."""
    r = subprocess.run(
        [require(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", path,
         "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-acodec", "pcm_s16le", "-"],
        capture_output=True, creationflags=_FLAGS,
    )
    if r.returncode != 0 or not r.stdout:
        msg = r.stderr.decode("utf-8", "replace").strip().splitlines()
        if not r.stdout and r.returncode == 0:
            raise RuntimeError("File không có đoạn âm thanh nào")
        raise RuntimeError("ffmpeg không đọc được file: " + (msg[-1] if msg else f"mã lỗi {r.returncode}"))
    return np.frombuffer(r.stdout, dtype=np.int16).copy()


def tempo(pcm: np.ndarray, factor: float, rate: int = 24000) -> np.ndarray:
    """Speed speech up (factor > 1) or down without changing pitch (ffmpeg atempo)."""
    if abs(factor - 1) < 0.01 or not len(pcm):
        return pcm
    r = subprocess.run(
        [require(), "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "s16le", "-ar", str(rate), "-ac", "1",
         "-i", "-", "-filter:a", f"atempo={factor:.4f}", "-f", "s16le", "-acodec", "pcm_s16le", "-"],
        input=pcm.astype(np.int16).tobytes(), capture_output=True, creationflags=_FLAGS,
    )
    if r.returncode != 0 or not r.stdout:
        return pcm
    return np.frombuffer(r.stdout, dtype=np.int16).copy()

"""PDF / PowerPoint -> one PNG per page or slide (+ its text and speaker notes) for the Ảnh → Video page.

PDF pages are rendered with PyMuPDF. PowerPoint files are exported by PowerPoint itself (COM, keeps
fonts and layout) when it is installed, else converted to PDF with LibreOffice."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

import store

router = APIRouter(prefix="/api")

DIR = store.AUDIO.parent / "imports"
MAX_FILE = 200 * 1024 * 1024
MAX_PAGES = 200
LONG_SIDE = 2400        # px of the rendered page's longer side (video is 1920 wide; Ken Burns zooms in)
_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

PPT_SCRIPT = r"""
param([string]$src, [string]$out, [int]$long)
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$hadOpen = $app.Presentations.Count
$pres = $app.Presentations.Open($src, -1, 0, 0)   # read-only, no window
try {
  $w = $pres.PageSetup.SlideWidth; $h = $pres.PageSetup.SlideHeight
  if ($w -ge $h) { $pw = $long; $ph = [int]($long * $h / $w) } else { $ph = $long; $pw = [int]($long * $w / $h) }
  $pages = @()
  $n = 0
  foreach ($s in $pres.Slides) {
    if ($s.SlideShowTransition.Hidden -eq -1) { continue }
    $n++
    if ($n -gt 200) { break }
    $name = 'p{0:D3}.png' -f $n
    $s.Export((Join-Path $out $name), 'PNG', $pw, $ph)
    $text = @()
    foreach ($sh in $s.Shapes) {
      if ($sh.HasTextFrame -and $sh.TextFrame.HasText) { $text += $sh.TextFrame.TextRange.Text }
    }
    $notes = ''
    try {
      foreach ($sh in $s.NotesPage.Shapes) {
        if ($sh.PlaceholderFormat.Type -eq 2 -and $sh.HasTextFrame) { $notes = $sh.TextFrame.TextRange.Text }
      }
    } catch {}
    $pages += @{ name = $name; text = ($text -join "`n"); notes = $notes }
  }
  ConvertTo-Json -InputObject @($pages) -Depth 3 | Out-File -FilePath (Join-Path $out 'pages.json') -Encoding utf8
} finally {
  $pres.Close()
  if ($hadOpen -eq 0) { $app.Quit() }   # never close PowerPoint if the user had it open
}
"""


def _cleanup_old() -> None:
    if not DIR.exists():
        return
    for d in DIR.iterdir():
        if d.is_dir() and time.time() - d.stat().st_mtime > 24 * 3600:
            shutil.rmtree(d, ignore_errors=True)


def _clean_text(t: str) -> str:
    t = (t or "").replace("\r", "\n").replace("\x0b", "\n")
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{2,}", "\n", t)).strip()


def _render_pdf(src: Path, out: Path) -> list[dict]:
    import pymupdf
    pages = []
    with pymupdf.open(src) as doc:
        if doc.page_count == 0:
            raise RuntimeError("PDF không có trang nào")
        for i, page in enumerate(doc):
            if i >= MAX_PAGES:
                break
            r = page.rect
            zoom = LONG_SIDE / max(r.width, r.height)
            name = f"p{i + 1:03d}.png"
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).save(out / name)
            pages.append({"name": name, "text": page.get_text(), "notes": ""})
    return pages


def _powerpoint_available() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CLSID").Close()
        return True
    except OSError:
        return False


def _soffice() -> str | None:
    for p in (shutil.which("soffice"), r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
        if p and Path(p).exists():
            return p
    return None


def _render_ppt(src: Path, out: Path, work: Path) -> tuple[list[dict], str]:
    if _powerpoint_available():
        script = work / "export.ps1"
        script.write_text(PPT_SCRIPT, encoding="utf-8-sig")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-File", str(script), "-src", str(src.resolve()), "-out", str(out.resolve()),
                            "-long", str(LONG_SIDE)],
                           capture_output=True, timeout=900, creationflags=_FLAGS)
        meta = out / "pages.json"
        if r.returncode == 0 and meta.exists():
            pages = json.loads(meta.read_text(encoding="utf-8-sig") or "[]")
            meta.unlink()
            return (pages if isinstance(pages, list) else [pages]), "PowerPoint"
        err = (r.stderr or r.stdout).decode("utf-8", "replace").strip().splitlines()
        if not _soffice():
            raise RuntimeError("PowerPoint không xuất được file: " + (err[-1] if err else f"mã lỗi {r.returncode}"))
    office = _soffice()
    if not office:
        raise RuntimeError("Cần Microsoft PowerPoint hoặc LibreOffice để đọc file trình chiếu. "
                           "Hoặc lưu file thành PDF rồi nhập lại.")
    r = subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(work), str(src)],
                       capture_output=True, timeout=900, creationflags=_FLAGS)
    pdf = work / (src.stem + ".pdf")
    if not pdf.exists():
        raise RuntimeError("LibreOffice không chuyển được file sang PDF")
    return _render_pdf(pdf, out), "LibreOffice"


@router.post("/slides/import")
async def slides_import(file: UploadFile = File(...)):
    import asyncio
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".pdf", ".pptx", ".ppt", ".pps", ".ppsx", ".odp"):
        raise HTTPException(400, "Chỉ nhận PDF hoặc file trình chiếu (PPTX, PPT, ODP)")
    data = await file.read()
    if len(data) > MAX_FILE:
        raise HTTPException(413, "File quá lớn (tối đa 200 MB)")
    _cleanup_old()
    iid = uuid.uuid4().hex[:12]
    out = DIR / iid
    out.mkdir(parents=True)
    work = Path(tempfile.mkdtemp(prefix="import_"))
    try:
        src = work / f"source{ext}"
        src.write_bytes(data)
        if ext == ".pdf":
            pages, via = await asyncio.to_thread(_render_pdf, src, out), "PDF"
        else:
            pages, via = await asyncio.to_thread(_render_ppt, src, out, work)
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(out, ignore_errors=True)
        raise HTTPException(422, str(e)) from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not pages:
        shutil.rmtree(out, ignore_errors=True)
        raise HTTPException(422, "Không có trang/slide nào (slide ẩn được bỏ qua)")
    return {"id": iid, "via": via, "pages": [{
        "url": f"/api/slides/import/{iid}/{p['name']}",
        "name": p["name"], "text": _clean_text(p.get("text", "")), "notes": _clean_text(p.get("notes", "")),
    } for p in pages]}


@router.get("/slides/import/{iid}/{name}")
def slides_import_file(iid: str, name: str):
    if not re.fullmatch(r"[0-9a-f]{12}", iid) or not re.fullmatch(r"p\d{3}\.png", name):
        raise HTTPException(404)
    p = DIR / iid / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png")

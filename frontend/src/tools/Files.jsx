import { useEffect, useMemo, useState } from 'react'
import { api } from '../api.js'
import { PageHeader } from '../components.jsx'

const KINDS = [
  ['all', 'Tất cả'],
  ['dubbing', 'Lồng tiếng'],
  ['slideshow', 'Ảnh → Video'],
  ['tts', 'Giọng nói'],
  ['preview', 'Nghe thử'],
]
const viName = (c) => { try { const n = new Intl.DisplayNames(['vi'], { type: 'language' }).of(c); return n.charAt(0).toLowerCase() + n.slice(1) } catch { return c } }

export const fmtSize = (b) => (b >= 1073741824 ? (b / 1073741824).toFixed(2) + ' GB'
  : b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB')

function fmtDate(iso) {
  const d = new Date(iso)
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const t = d.toLocaleTimeString('vi', { hour: '2-digit', minute: '2-digit' })
  if (d >= today) return `Hôm nay ${t}`
  if (d >= new Date(today - 86400000)) return `Hôm qua ${t}`
  return d.toLocaleDateString('vi') + ' ' + t
}

/** Extract the 12-hex batch id from an /audio/... url. */
export const batchOf = (url) => (url || '').match(/\/([0-9a-f]{12})_\d{3}/)?.[1] || ''

export default function FilesPage() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const [kind, setKind] = useState('all')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(new Set())
  const [open, setOpen] = useState('')
  const [days, setDays] = useState(7)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')

  const load = () => api.files().then((d) => { setData(d); setErr('') }).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])

  const list = useMemo(() => {
    if (!data) return []
    const s = q.trim().toLowerCase()
    return data.groups.filter((g) => (kind === 'all' || g.kind === kind) && (!s || g.title.toLowerCase().includes(s)))
  }, [data, kind, q])
  const selSize = list.filter((g) => sel.has(g.batch)).reduce((n, g) => n + g.size, 0)
  const allOn = list.length > 0 && list.every((g) => sel.has(g.batch))

  function toggle(b) { setSel((s) => { const n = new Set(s); n.has(b) ? n.delete(b) : n.add(b); return n }) }
  function toggleAll() { setSel(allOn ? new Set() : new Set(list.map((g) => g.batch))) }

  async function remove(batches, what) {
    if (!batches.length || !confirm(`Xoá vĩnh viễn ${what}? Không khôi phục được.`)) return
    setBusy(true)
    try {
      const r = await api.deleteFiles(batches)
      setMsg(`Đã xoá ${r.files} file, giải phóng ${fmtSize(r.freed)}.`)
      setSel(new Set())
      await load()
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  async function cleanup() {
    const kinds = kind === 'all' ? ['dubbing', 'slideshow', 'tts', 'preview'] : [kind]
    const label = kind === 'all' ? 'mọi loại' : KINDS.find((k) => k[0] === kind)[1]
    if (!confirm(`Xoá vĩnh viễn file (${label}) cũ hơn ${days} ngày? Không khôi phục được.`)) return
    setBusy(true)
    try {
      const r = await api.cleanupFiles(days, kinds)
      setMsg(r.groups ? `Đã dọn ${r.groups} mục (${r.files} file), giải phóng ${fmtSize(r.freed)}.` : 'Không có file nào cũ hơn mốc đã chọn.')
      await load()
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  const t = data?.totals || {}
  return (
    <>
      <PageHeader title="Quản lý file" subtitle="Mọi file app đã tạo: lồng tiếng, video từ ảnh, giọng nói, nghe thử. Xem lại, tải về, mở thư mục hoặc xoá bớt cho nhẹ máy. File nghe thử tự xoá sau 1 ngày." />

      <div className="card section">
        <div className="files-stats">
          <div><b>{data ? fmtSize(data.size) : '…'}</b><span>tổng dung lượng</span></div>
          {['dubbing', 'slideshow', 'tts', 'preview'].map((k) => t[k] && (
            <div key={k}><b>{fmtSize(t[k].size)}</b><span>{t[k].label} · {t[k].count}</span></div>
          ))}
          {data && <button className="btn tiny" style={{ marginLeft: 'auto' }} onClick={() => api.openFilesFolder().catch((e) => setErr(e.message))}
            title={data.folder}>📂 Mở thư mục</button>}
        </div>

        {data?.samples && (
          <div className="row wrap small muted samples-line">
            🎧 Mẫu nghe thử giọng (thư mục riêng <code>data/samples</code>): {data.samples.count} file · {fmtSize(data.samples.size)}.
            Mỗi giọng chỉ tạo một lần, lần sau phát lại file có sẵn.
            {data.samples.count > 0 && <button className="btn tiny" disabled={busy} onClick={async () => {
              if (!confirm('Xoá các file mẫu nghe thử giọng? Lần nghe thử sau app sẽ tạo lại (giọng Gemini sẽ tốn lại lượt).')) return
              const r = await api.clearSamples(); setMsg(`Đã xoá ${r.files} mẫu, giải phóng ${fmtSize(r.freed)}.`); load()
            }}>Xoá mẫu</button>}
          </div>
        )}

        <div className="row wrap files-bar">
          <div className="tabs-inline">
            {KINDS.filter(([k]) => k !== 'preview' || t.preview).map(([k, l]) => (
              <button key={k} className={kind === k ? 'on' : ''} onClick={() => { setKind(k); setSel(new Set()) }}>
                {l}{k !== 'all' && t[k] ? ` (${t[k].count})` : k === 'all' && data ? ` (${data.groups.length})` : ''}
              </button>
            ))}
          </div>
          <input className="files-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm theo tên / nội dung…" />
        </div>

        <div className="row wrap files-bar">
          <label className="row small"><input type="checkbox" checked={allOn} onChange={toggleAll} disabled={!list.length} /> Chọn tất cả</label>
          <button className="btn tiny danger" disabled={!sel.size || busy}
            onClick={() => remove([...sel], `${sel.size} mục đã chọn (${fmtSize(selSize)})`)}>🗑 Xoá đã chọn{sel.size ? ` (${sel.size})` : ''}</button>
          <span style={{ marginLeft: 'auto' }} className="row small">Dọn file cũ hơn
            <select value={days} onChange={(e) => setDays(+e.target.value)}>
              {[1, 3, 7, 14, 30, 90].map((d) => <option key={d} value={d}>{d} ngày</option>)}
            </select>
            <button className="btn tiny" disabled={busy} onClick={cleanup}>🧹 Dọn</button>
          </span>
        </div>
        {msg && <div className="ok-msg">{msg}</div>}
        {err && <div className="error">{err}</div>}

        <div className="files-list">
          {data && !list.length && <div className="muted small" style={{ padding: 16 }}>Không có file nào.</div>}
          {list.map((g) => (
            <div key={g.batch} className={'file-row' + (sel.has(g.batch) ? ' sel' : '')}>
              <div className="file-main">
                <input type="checkbox" checked={sel.has(g.batch)} onChange={() => toggle(g.batch)} />
                <span className={'tag kind-' + g.kind}>{g.kind_label}</span>
                <button className="file-title" title="Xem / nghe" onClick={() => setOpen(open === g.batch ? '' : g.batch)}>
                  {g.title}{g.kind === 'dubbing' && g.target ? ` · sang ${viName(g.target)}` : ''}
                </button>
                <span className="muted small nowrap">{fmtDate(g.created)}</span>
                <span className="muted small nowrap file-size">{fmtSize(g.size)}</span>
                <span className="file-actions">
                  {g.main_url && <a className="btn tiny" href={g.main_url} download title="Tải file chính">⬇</a>}
                  {g.main_url && <button className="btn tiny" title="Mở thư mục" onClick={() => api.reveal(g.main_url).catch((e) => setErr(e.message))}>📂</button>}
                  <button className="btn tiny danger" title="Xoá" disabled={busy} onClick={() => remove([g.batch], `"${g.title.slice(0, 60)}" (${g.files.length} file, ${fmtSize(g.size)})`)}>🗑</button>
                </span>
              </div>
              {open === g.batch && (
                <div className="file-detail">
                  {g.main_ext === 'mp4' ? <video className="media-preview" src={g.main_url} controls />
                    : g.main_url ? <audio src={g.main_url} controls style={{ width: '100%' }} /> : null}
                  <div className="row wrap small">
                    {g.files.map((f) => <a key={f.name} href={f.url} download className="file-chip">{f.name} · {fmtSize(f.size)}</a>)}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </>
  )
}

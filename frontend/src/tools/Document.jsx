import { useState } from 'react'
import { api } from '../api.js'
import { DEFAULT_VOICE, JobStatus, PageHeader, VoicePicker, useJob, voiceCfg } from '../components.jsx'
import { estimateSeconds, fmtTime, loadJSON, saveJSON } from '../util.js'

export default function DocumentPage() {
  const [file, setFile] = useState(null)
  const [text, setText] = useState('')
  const [voice, setVoiceState] = useState(() => loadJSON('doc:voice', DEFAULT_VOICE))
  const [pause, setPause] = useState(400)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [drag, setDrag] = useState(false)
  const { job, error, busy, start } = useJob()

  const setVoice = (v) => { setVoiceState(v); saveJSON('doc:voice', v) }

  async function load(f) {
    if (!f) return
    setErr('')
    setLoading(true)
    try {
      const r = await api.docExtract(f)
      setFile(r)
      setText(r.text)
    } catch (e) {
      setErr(e.message)
    } finally {
      setLoading(false)
    }
  }

  const base = file?.filename?.replace(/\.[^.]+$/, '') || 'tai-lieu'

  return (
    <>
      <PageHeader title="Tài liệu → Giọng nói" subtitle="Chuyển PDF, Word và file văn bản thành một file audio. Phù hợp để nghe sách, bài báo, tài liệu học tập." />
      <div className="tool-grid">
        <div className="card section">
          <label
            className={'dropzone' + (drag ? ' drag' : '')}
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); load(e.dataTransfer.files[0]) }}
          >
            <input type="file" accept=".pdf,.docx,.txt,.md" hidden onChange={(e) => load(e.target.files[0])} />
            <div className="dz-icon">📄</div>
            <div><b>Nhấn để chọn</b> hoặc kéo thả file vào đây</div>
            <div className="muted small">PDF, DOCX, TXT, MD · tối đa 30 MB</div>
          </label>
          {loading && <div className="hint">Đang đọc file…</div>}
          {file && (
            <div className="file-info">
              <b>{file.filename}</b>
              <span className="muted small">{file.pages ? `${file.pages} trang · ` : ''}{text.length.toLocaleString('vi-VN')} ký tự · ước tính ~{fmtTime(estimateSeconds(text.length) / voice.speed)}</span>
            </div>
          )}
          {err && <div className="error">{err}</div>}
          <textarea className="doc-text" value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Nội dung trích từ tài liệu sẽ hiện ở đây. Bạn có thể sửa hoặc dán văn bản trực tiếp." />
          {!file && text && <div className="muted small">{text.length.toLocaleString('vi-VN')} ký tự</div>}
        </div>

        <div className="card section side">
          <h3>Giọng đọc</h3>
          <VoicePicker value={voice} onChange={setVoice} />
          <label className="row small">Nghỉ giữa các đoạn
            <input type="number" min="0" max="5000" step="50" value={pause} onChange={(e) => setPause(+e.target.value)} style={{ width: 70 }} /> ms
          </label>
          <div className="actions">
            <button className="btn primary" disabled={busy || !text.trim()} onClick={() =>
              start(api.docTts({ text, voice: voiceCfg(voice), title: file?.filename || '', paragraph_pause_ms: pause }))}>
              {busy ? 'Đang tạo…' : '✨ Chuyển thành audio'}
            </button>
          </div>
          <JobStatus job={job} error={error} filename={`${base}.mp3`} />
        </div>
      </div>
    </>
  )
}

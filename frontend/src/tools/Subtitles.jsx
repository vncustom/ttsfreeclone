import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { ModelsLine, PageHeader, useJob } from '../components.jsx'
import { fmtTime, langLabel } from '../util.js'

const LANGS = ['vi', 'en', 'zh', 'ja', 'ko', 'th', 'id', 'fr', 'de', 'es', 'pt', 'it', 'ru', 'hi', 'ar']

/** Pass an SRT to another tool page (SRT → Giọng nói / Dịch SRT). */
export function sendSrt(srt, name, page, video) {
  // the video File itself stays in memory (same tab, hash navigation) for the dubbing step
  if (video) window.__dubVideo = video
  sessionStorage.setItem('srt:handoff', JSON.stringify({ srt, name, page }))
  location.hash = '#' + page
}
export function takeSrt(page) {
  try {
    const h = JSON.parse(sessionStorage.getItem('srt:handoff') || 'null')
    if (h && h.page === page) { sessionStorage.removeItem('srt:handoff'); return h }
  } catch { /* ignore */ }
  return null
}

function download(text, name) {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/x-subrip;charset=utf-8' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function Progress({ job, error }) {
  if (error) return <div className="error">{error}</div>
  if (!job || job.status === 'done') return null
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0
  return (
    <div className="job">
      <div className="row"><span className="spinner" /> <span>{job.message || 'Đang xử lý…'}</span>
        {job.total > 0 && <span className="muted small" style={{ marginLeft: 'auto' }}>{job.done}/{job.total}</span>}</div>
      <div className="bar"><div style={{ width: pct + '%' }} /></div>
    </div>
  )
}

/** SRT -> plain text: one line per block, no numbers or timecodes. */
export function srtToText(srt) {
  return srt.replace(/\r/g, '').split(/\n\s*\n/).map((block) => block.split('\n')
    .filter((l) => l.trim() && !/^\d+$/.test(l.trim()) && !/-->/.test(l)).join(' ').trim())
    .filter(Boolean).join('\n') + '\n'
}

function downloadText(text, name) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function SrtResult({ srt, setSrt, name, extra, actions, tabs, models }) {
  return (
    <div className="card section">
      <h3><span className="step">✓</span> Kết quả {extra}</h3>
      <ModelsLine groups={models} />
      {tabs}
      <textarea className="mono srt-out" value={srt} onChange={(e) => setSrt(e.target.value)} />
      <div className="actions wrap">
        <button className="btn" onClick={() => download(srt, name)}>⬇ Tải {name}</button>
        <button className="btn" title="Chỉ lời thoại, không số thứ tự và mốc thời gian"
          onClick={() => downloadText(srtToText(srt), name.replace(/\.srt$/i, '') + '.txt')}>⬇ Tải .txt (không mốc thời gian)</button>
        <button className="btn" onClick={() => navigator.clipboard.writeText(srt)}>📋 Sao chép</button>
        {actions}
      </div>
    </div>
  )
}

// ------------------------------------------------------------ Video → SRT
export function VideoSrtPage() {
  const [file, setFile] = useState(null)
  const [mediaUrl, setMediaUrl] = useState('')
  const [lang, setLang] = useState('vi')
  const [speakers, setSpeakers] = useState(false)
  const [srt, setSrt] = useState('')
  const [trSrt, setTrSrt] = useState('')        // translated version, if asked for
  const [view, setView] = useState('orig')      // orig | tr
  const [info, setInfo] = useState(null)
  const [translate, setTranslate] = useState(() => localStorage.getItem('v2srt:translate') === '1')
  const [target, setTarget] = useState(() => localStorage.getItem('v2srt:target') || 'en')
  const { job, error, busy, start } = useJob()

  useEffect(() => () => mediaUrl && URL.revokeObjectURL(mediaUrl), [mediaUrl])

  function onFile(f) {
    if (!f) return
    setFile(f)
    setSrt('')
    setTrSrt('')
    setInfo(null)
    setMediaUrl(URL.createObjectURL(f))
  }
  function toggleTranslate() {
    const on = !translate
    setTranslate(on)
    localStorage.setItem('v2srt:translate', on ? '1' : '0')
  }

  const sameLang = translate && lang && lang === target
  async function run() {
    const j = await start(api.transcribe(file, lang, speakers, translate && !sameLang ? target : ''))
    if (j?.status === 'done') {
      setSrt(j.result.srt)
      setTrSrt(j.result.translated_srt || '')
      setView(j.result.translated_srt ? 'tr' : 'orig')
      setInfo({ cues: j.result.cues.length, duration: j.result.duration, target: j.result.target, untranslated: j.result.untranslated,
        models: [['Nghe chép', j.result.models], ['Dịch', j.result.translate_models]] })
    }
  }

  const base = (file?.name || 'phu-de').replace(/\.[^.]+$/, '')
  const isVideo = file?.type.startsWith('video')
  const showTr = view === 'tr' && trSrt
  const curSrt = showTr ? trSrt : srt
  const curName = showTr ? `${base}.${info?.target || target}.srt` : `${base}.srt`

  return (
    <>
      <PageHeader title="Video → SRT" subtitle="Tạo phụ đề tự động từ video hoặc file âm thanh: ffmpeg tách tiếng trên máy, Gemini nhận dạng lời nói kèm mốc thời gian." />

      <div className="card section">
        <h3><span className="step">1</span> Chọn video / audio</h3>
        <label className="dropzone" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files[0]) }}>
          <input type="file" accept="video/*,audio/*,.mkv,.mov,.avi,.flv,.m4a,.flac,.ogg,.opus" hidden onChange={(e) => onFile(e.target.files[0])} />
          <div className="dz-icon">🎞️</div>
          <div><b>Nhấn để tải lên</b> hoặc kéo thả (mp4, mkv, mov, mp3, wav, m4a…; tối đa 1 GB)</div>
          {file && <div className="muted small">{file.name} · {(file.size / 1048576).toFixed(1)} MB</div>}
        </label>
        {mediaUrl && (isVideo
          ? <video className="media-preview" src={mediaUrl} controls />
          : <audio src={mediaUrl} controls style={{ width: '100%' }} />)}
      </div>

      <div className="card section">
        <h3><span className="step">2</span> Tuỳ chọn</h3>
        <div className="form-grid">
          <label>Ngôn ngữ nói trong video
            <select value={lang} onChange={(e) => setLang(e.target.value)}>
              <option value="">Tự nhận biết</option>
              {LANGS.map((l) => <option key={l} value={l}>{langLabel(l)}</option>)}
            </select>
          </label>
          <label className="row small" style={{ alignSelf: 'end', fontWeight: 400 }}>
            <input type="checkbox" checked={speakers} onChange={(e) => setSpeakers(e.target.checked)} />
            Phân biệt người nói ([A], [B]…)
          </label>
        </div>
        <div className="translate-row">
          <button type="button" role="switch" aria-checked={translate} className={'switch' + (translate ? ' on' : '')} onClick={toggleTranslate}>
            <span className="knob" />
          </button>
          <span className="switch-label" onClick={toggleTranslate}>🌐 Dịch phụ đề</span>
          {translate && (
            <label className="row small">sang
              <select value={target} onChange={(e) => { setTarget(e.target.value); localStorage.setItem('v2srt:target', e.target.value) }}>
                {LANGS.map((l) => <option key={l} value={l}>{langLabel(l)}</option>)}
              </select>
            </label>
          )}
          {translate && <span className="muted small">{sameLang ? 'Cùng ngôn ngữ với video, sẽ không dịch.' : 'Thêm 1 lượt Gemini văn bản cho mỗi 80 câu. Kết quả có cả bản gốc và bản dịch.'}</span>}
        </div>
        <div className="muted small">Video được cắt thành đoạn ~5 phút; mỗi đoạn là 1 lượt gọi Gemini (model văn bản, không tốn lượt TTS). Mốc thời gian có thể lệch khoảng ±0,3 giây, bạn sửa được ngay bên dưới.</div>
        <div className="actions">
          <button className="btn primary" disabled={!file || busy} onClick={run}>
            {busy ? 'Đang xử lý…' : translate && !sameLang ? `📝 Tạo phụ đề + dịch sang ${langLabel(target).split(' - ')[0]}` : '📝 Tạo phụ đề'}
          </button>
        </div>
        <Progress job={job} error={error} />
      </div>

      {srt && (
        <SrtResult srt={curSrt} setSrt={showTr ? setTrSrt : setSrt} name={curName} models={info?.models}
          extra={info && <span className="pill">{info.cues} block · {fmtTime(info.duration)}
            {trSrt && info.untranslated > 0 ? ` · ${info.untranslated} câu chưa dịch` : ''}</span>}
          tabs={trSrt && (
            <div className="tabs-inline" style={{ marginBottom: 8 }}>
              <button className={view === 'orig' ? 'on' : ''} onClick={() => setView('orig')}>Bản gốc</button>
              <button className={view === 'tr' ? 'on' : ''} onClick={() => setView('tr')}>Bản dịch · {langLabel(info?.target || target).split(' - ')[0]}</button>
            </div>
          )}
          actions={<>
            {!showTr && <button className="btn" onClick={() => sendSrt(srt, base, 'srttr', isVideo && file)}>🌐 Dịch phụ đề này</button>}
            <button className="btn primary" onClick={() => sendSrt(curSrt, showTr ? `${base}.${info?.target}` : base, 'srt', isVideo && file)}>🎙 Lồng tiếng</button>
          </>} />
      )}
    </>
  )
}

// ------------------------------------------------------------ dubbing step (used by SRT → Giọng nói)
export function DubStep({ audioUrl, cues, base }) {
  const [file, setFile] = useState(() => window.__dubVideo || null)
  const [orig, setOrig] = useState(() => +(localStorage.getItem('dub:orig') ?? 15))
  const [subs, setSubs] = useState(() => localStorage.getItem('dub:subs') || 'soft')
  const { job, error, busy, start } = useJob()

  useEffect(() => localStorage.setItem('dub:orig', orig), [orig])
  useEffect(() => localStorage.setItem('dub:subs', subs), [subs])

  function onFile(f) {
    if (!f) return
    window.__dubVideo = f
    setFile(f)
  }

  function run() {
    start(api.dub(file, {
      audio_url: audioUrl,
      cues: cues.map(({ start, end, text }) => ({ start, end, text })),
      orig_volume: orig / 100,
      subs,
    }))
  }

  const r = job?.status === 'done' ? job.result : null
  return (
    <div className="card section">
      <h3><span className="step">5</span> Ghép vào video <span className="muted small">(tuỳ chọn)</span></h3>
      <label className="dropzone slim" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files[0]) }}>
        <input type="file" accept="video/*,.mkv,.mov,.avi,.flv,.webm" hidden onChange={(e) => onFile(e.target.files[0])} />
        {file
          ? <div>🎞️ <b>{file.name}</b> <span className="muted small">· {(file.size / 1048576).toFixed(1)} MB · nhấn để đổi</span></div>
          : <div><b>Chọn video gốc</b> hoặc kéo thả vào đây</div>}
      </label>
      <div className="form-grid">
        <label>Tiếng gốc của video <b>{orig}%</b>
          <input type="range" min="0" max="100" step="5" value={orig} onChange={(e) => setOrig(+e.target.value)} />
          <span className="muted small" style={{ fontWeight: 400 }}>0% = thay hẳn tiếng; 10–20% = giữ nhạc nền nhỏ</span>
        </label>
        <label style={{ gridColumn: 'span 2' }}>Phụ đề
          <select value={subs} onChange={(e) => setSubs(e.target.value)}>
            <option value="none">Không kèm phụ đề</option>
            <option value="soft">Phụ đề bật/tắt được (nhanh, giữ nguyên chất lượng hình)</option>
            <option value="burn">In cứng lên hình (luôn hiện, phải mã hoá lại hình)</option>
          </select>
        </label>
      </div>
      <div className="actions">
        <button className="btn primary" disabled={!file || busy} onClick={run}>{busy ? 'Đang ghép…' : '🎬 Xuất video lồng tiếng'}</button>
      </div>
      <Progress job={job} error={error} />
      {r && (
        <div className="job done">
          <div className="row"><b>✅ Video đã sẵn sàng</b>
            <span className="muted small">{fmtTime(r.duration)} · {(r.size / 1048576).toFixed(1)} MB</span></div>
          <video className="media-preview" src={r.url} controls />
          <div className="row"><a className="btn" href={r.url} download={`${base}-long-tieng.mp4`}>⬇ Tải MP4</a></div>
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------ Dịch SRT
export function TranslateSrtPage() {
  const [src, setSrc] = useState('')
  const [name, setName] = useState('')
  const [target, setTarget] = useState(() => localStorage.getItem('srttr:target') || 'vi')
  const [notes, setNotes] = useState('')
  const [out, setOut] = useState('')
  const [left, setLeft] = useState(0)
  const [models, setModels] = useState([])
  const [err, setErr] = useState('')
  const { job, error, busy, start } = useJob()

  useEffect(() => {
    const h = takeSrt('srttr')
    if (h) { setSrc(h.srt); setName(h.name || '') }
  }, [])
  useEffect(() => localStorage.setItem('srttr:target', target), [target])

  async function onFile(f) {
    if (!f) return
    if (f.size > 5 * 1024 * 1024) return setErr('File quá lớn (tối đa 5 MB)')
    setErr('')
    setName(f.name.replace(/\.[^.]+$/, ''))
    setSrc(await f.text())
  }

  async function run() {
    setOut('')
    const j = await start(api.translateSrt({ srt: src, target, notes }))
    if (j?.status === 'done') { setOut(j.result.srt); setLeft(j.result.untranslated); setModels(j.result.models || []) }
  }

  const blocks = (src.match(/-->/g) || []).length
  const outName = `${name || 'phu-de'}.${target}`

  return (
    <>
      <PageHeader title="Dịch SRT" subtitle="Dịch file phụ đề sang ngôn ngữ khác bằng Gemini, giữ nguyên số block và mốc thời gian, rồi lồng tiếng ngay." />

      <div className="card section">
        <h3><span className="step">1</span> Phụ đề gốc {blocks > 0 && <span className="pill">{blocks} block</span>}</h3>
        <label className="dropzone slim" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files[0]) }}>
          <input type="file" accept=".srt,.txt" hidden onChange={(e) => onFile(e.target.files[0])} />
          <div><b>Tải file .srt</b> hoặc dán vào ô bên dưới</div>
        </label>
        <textarea className="mono" rows={10} value={src} onChange={(e) => setSrc(e.target.value)} placeholder="1&#10;00:00:01,000 --> 00:00:03,000&#10;Hello world" />
        {err && <div className="error">{err}</div>}
      </div>

      <div className="card section">
        <h3><span className="step">2</span> Dịch sang</h3>
        <div className="form-grid">
          <label>Ngôn ngữ đích
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              {LANGS.map((l) => <option key={l} value={l}>{langLabel(l)}</option>)}
            </select>
          </label>
          <label style={{ gridColumn: 'span 2' }}>Ghi chú cho người dịch (tuỳ chọn)
            <input type="text" value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)}
              placeholder="VD: xưng hô anh – em, giữ nguyên tên riêng, văn phong trẻ trung" />
          </label>
        </div>
        <div className="actions">
          <button className="btn primary" disabled={!blocks || busy} onClick={run}>{busy ? 'Đang dịch…' : '🌐 Dịch phụ đề'}</button>
        </div>
        <Progress job={job} error={error} />
      </div>

      {out && (
        <SrtResult srt={out} setSrt={setOut} name={`${outName}.srt`} models={[['Dịch', models]]}
          extra={left > 0 && <span className="pill">{left} block giữ nguyên</span>}
          actions={<button className="btn primary" onClick={() => sendSrt(out, outName, 'srt')}>🎙 Lồng tiếng</button>} />
      )}
    </>
  )
}

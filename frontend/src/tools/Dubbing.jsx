import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { DEFAULT_VOICE, ModelsLine, PageHeader, VoicePicker, useJob, voiceCfg } from '../components.jsx'
import { langLabel, loadJSON, saveJSON } from '../util.js'
import { batchOf } from './Files.jsx'

const LANGS = ['vi', 'en', 'zh', 'ja', 'ko', 'th', 'id', 'ms', 'fil', 'km', 'lo', 'fr', 'de', 'es', 'pt', 'it', 'ru', 'hi', 'ar', 'tr', 'nl', 'pl', 'uk']
const ACCEPT = '.mp4,.mkv,.mov,.mxf,.avi,.webm,.m4v,.ts,.mts,.flv,.wmv'
// "Tiếng Việt" -> "tiếng Việt" (only the first letter is lowered)
const viName = (c) => { try { const n = new Intl.DisplayNames(['vi'], { type: 'language' }).of(c); return n.charAt(0).toLowerCase() + n.slice(1) } catch { return c } }

function fmtElapsed(s) {
  s = Math.round(s)
  const m = Math.floor(s / 60), sec = s % 60
  return m ? `${m} phút${sec ? ` ${sec} giây` : ''}` : `${sec} giây`
}

const DEFAULT_OPTS = { src_lang: '', target: 'vi', orig_volume: 0.15, subs: 'soft', shorten: true, notes: '' }

export default function DubbingPage() {
  const [mode, setMode] = useState(() => loadJSON('dubbing:mode', 'link'))
  const [url, setUrl] = useState('')
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState('')
  const [opts, setOptsState] = useState(() => ({ ...DEFAULT_OPTS, ...loadJSON('dubbing:opts', {}) }))
  const [voice, setVoiceState] = useState(() => loadJSON('dubbing:voice', DEFAULT_VOICE))
  const [results, setResults] = useState(() => loadJSON('dubbing:results', []))
  const { job, error, busy, start } = useJob()
  const seen = useRef(null)

  const setOpt = (patch) => setOptsState((o) => { const n = { ...o, ...patch }; saveJSON('dubbing:opts', n); return n })
  const setVoice = (v) => { setVoiceState(v); saveJSON('dubbing:voice', v) }
  const pickMode = (m) => { setMode(m); saveJSON('dubbing:mode', m) }

  // the voice list follows the target language
  useEffect(() => {
    if (voice.lang !== opts.target && !voice.voice_id.startsWith('gemini:')) setVoice({ ...voice, lang: opts.target })
  }, [opts.target])  // eslint-disable-line

  useEffect(() => {
    if (!file) { setPreview(''); return }
    const u = URL.createObjectURL(file)
    setPreview(u)
    return () => URL.revokeObjectURL(u)
  }, [file])

  // drop cards whose files were deleted (here or in Quản lý file)
  useEffect(() => {
    api.files().then((d) => {
      const alive = new Set(d.groups.map((g) => g.batch))
      setResults((rs) => { const n = rs.filter((r) => alive.has(batchOf(r.url))); if (n.length !== rs.length) saveJSON('dubbing:results', n); return n })
    }).catch(() => {})
  }, [])
  const dropResult = (id) => setResults((rs) => { const n = rs.filter((x) => x.id !== id); saveJSON('dubbing:results', n); return n })

  // keep finished jobs as result cards (also after a reload)
  useEffect(() => {
    if (job?.status === 'done' && job.result && seen.current !== job.id) {
      seen.current = job.id
      const r = { ...job.result, id: job.id, at: Date.now() }
      delete r.cues
      setResults((rs) => { const n = [r, ...rs].slice(0, 20); saveJSON('dubbing:results', n); return n })
    }
  }, [job])

  const ready = mode === 'link' ? /^https?:\/\/\S+$/i.test(url.trim()) : !!file
  function go() {
    start(api.dubbing({
      file: mode === 'file' ? file : null,
      url: mode === 'link' ? url.trim() : '',
      voice: voiceCfg(voice),
      options: opts,
    }))
  }
  const pct = job?.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : 0

  return (
    <>
      <PageHeader title="Lồng tiếng" subtitle="Dán link video (YouTube, Facebook, TikTok…) hoặc chọn file. App tự nghe lời nói, dịch sang ngôn ngữ bạn chọn, đọc bằng giọng mới khớp thời gian và trả về video đã lồng tiếng kèm phụ đề." />

      <div className="card section">
        <h3><span className="step">1</span> Video</h3>
        <div className="seg">
          <button className={mode === 'link' ? 'on' : ''} onClick={() => pickMode('link')}>🔗 Dán link</button>
          <button className={mode === 'file' ? 'on' : ''} onClick={() => pickMode('file')}>📁 Chọn file trên máy</button>
        </div>
        {mode === 'link' ? (
          <input className="url-input" value={url} onChange={(e) => setUrl(e.target.value)}
            placeholder="https://www.youtube.com/watch?v=…  ·  facebook.com/…  ·  tiktok.com/…" />
        ) : (
          <label className="dropzone slim" onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setFile(f) }}>
            <input type="file" accept={ACCEPT} hidden onChange={(e) => { setFile(e.target.files[0] || null); e.target.value = '' }} />
            <div>🎞️ {file ? <><b>{file.name}</b> · {(file.size / 1048576).toFixed(1)} MB · nhấn để đổi</> : <><b>Chọn video</b> MP4, MKV, MOV, MXF… hoặc kéo thả vào đây</>}</div>
          </label>
        )}
        {mode === 'file' && preview && <video className="media-preview" src={preview} controls />}
      </div>

      <div className="card section">
        <h3><span className="step">2</span> Ngôn ngữ</h3>
        <div className="form-grid">
          <label>Ngôn ngữ gốc của video
            <select value={opts.src_lang} onChange={(e) => setOpt({ src_lang: e.target.value })}>
              <option value="">🔍 Tự nhận diện</option>
              {LANGS.map((l) => <option key={l} value={l}>{langLabel(l)}</option>)}
            </select>
          </label>
          <label>Dịch và lồng tiếng sang
            <select value={opts.target} onChange={(e) => setOpt({ target: e.target.value })}>
              {LANGS.map((l) => <option key={l} value={l}>{langLabel(l)}</option>)}
            </select>
          </label>
          <label>Ghi chú cho bản dịch (tuỳ chọn)
            <input value={opts.notes} onChange={(e) => setOpt({ notes: e.target.value })} placeholder="VD: xưng hô bạn/mình, giữ nguyên tên sản phẩm" />
          </label>
        </div>
        <div className="muted small">Nhận dạng lời nói và dịch bằng Gemini (dịch dùng <code>gemini-flash-lite-latest</code>, hết lượt thì tự chuyển model khác).</div>
      </div>

      <div className="card section">
        <h3><span className="step">3</span> Giọng lồng tiếng</h3>
        <VoicePicker value={voice} onChange={setVoice} />
      </div>

      <div className="card section">
        <h3><span className="step">4</span> Tuỳ chọn & lồng tiếng</h3>
        <div className="form-grid">
          <label>Tiếng gốc giữ lại <b>{Math.round(opts.orig_volume * 100)}%</b>
            <input type="range" min="0" max="0.6" step="0.05" value={opts.orig_volume} onChange={(e) => setOpt({ orig_volume: +e.target.value })} />
          </label>
          <label>Phụ đề trong video
            <select value={opts.subs} onChange={(e) => setOpt({ subs: e.target.value })}>
              <option value="soft">Kèm phụ đề (bật/tắt được)</option>
              <option value="burn">In cứng lên hình</option>
              <option value="none">Không kèm</option>
            </select>
          </label>
          <label className="row small" style={{ fontWeight: 400 }}>
            <input type="checkbox" checked={opts.shorten} onChange={(e) => setOpt({ shorten: e.target.checked })} />
            Soát sửa: rút gọn câu dịch quá dài so với thời lượng (đỡ phải đọc quá nhanh)
          </label>
        </div>
        <div className="actions">
          <button className="btn primary" disabled={!ready || busy} onClick={go}>{busy ? 'Đang lồng tiếng…' : '🎬 Lồng tiếng'}</button>
        </div>
        {error && <div className="error">{error}</div>}
        {job && job.status !== 'done' && !error && (
          <div className="job">
            <div className="row"><span className="spinner" /> <span>{job.message || 'Đang xử lý…'}</span>
              <span className="muted small" style={{ marginLeft: 'auto' }}>{pct}%</span></div>
            <div className="bar"><div style={{ width: pct + '%' }} /></div>
          </div>
        )}
      </div>

      {results.length > 0 && (
        <div className="dub-results">
          {results.length > 1 && (
            <div className="row small muted">
              {results.length} video đã lồng tiếng ·
              <a href="#files">Quản lý tất cả file</a>
            </div>
          )}
          {results.map((r) => <DubResult key={r.id} r={r} onRemove={() => dropResult(r.id)} />)}
        </div>
      )}
    </>
  )
}

function DubResult({ r, onRemove }) {
  const video = useRef(null)
  const [subsOn, setSubsOn] = useState(true)
  const [msg, setMsg] = useState('')
  useEffect(() => {
    const t = video.current?.textTracks?.[0]
    if (t) t.mode = subsOn ? 'showing' : 'hidden'
  }, [subsOn])
  const name = (r.title || 'video').replace(/[\\/:*?"<>|]+/g, ' ').trim()
  const facts = [
    `Xong trong ${fmtElapsed(r.elapsed)}`,
    `${r.lines} câu đã lồng tiếng`,
    r.revised ? `soát sửa ${r.revised} câu` : null,
    `dùng giọng ${r.voice_name}`,
    r.src_lang && !r.same_lang ? `gốc: ${viName(r.src_lang)}` : null,
    !r.models && r.text_model ? `dịch: ${r.text_model}` : null,
  ].filter(Boolean).join(' · ')
  async function reveal() {
    try { await api.reveal(r.url); setMsg('') } catch (e) { setMsg(e.message) }
  }
  async function del() {
    if (!confirm(`Xoá vĩnh viễn "${name}" (video, phụ đề, giọng MP3) khỏi máy? Không khôi phục được.\n\nNếu đã tải về rồi thì bản đã tải vẫn còn.`)) return
    try { await api.deleteFiles([batchOf(r.url)]); onRemove() } catch (e) { setMsg(e.message) }
  }
  return (
    <div className="card dub-result">
      <div className="row">
        <h3 className="dub-title">{name} · sang {viName(r.target)}</h3>
        <span style={{ marginLeft: 'auto' }} />
        <button className="btn tiny" title="Ẩn khỏi danh sách này, file vẫn giữ trên máy (xem ở Quản lý file)" onClick={onRemove}>Ẩn</button>
        <button className="btn tiny danger" title="Xoá video và các file đi kèm khỏi máy" onClick={del}>🗑 Xoá</button>
      </div>
      <div className="muted dub-facts">{facts}</div>
      {r.models && <ModelsLine groups={[['Nghe chép', r.models.transcribe], ['Dịch', r.models.translate], ['Rút gọn', r.models.shorten]]} />}
      <video ref={video} className="media-preview" src={r.url} controls crossOrigin="anonymous"
        onLoadedMetadata={(e) => { const t = e.target.textTracks?.[0]; if (t) t.mode = subsOn ? 'showing' : 'hidden' }}>
        {r.vtt_url && <track kind="subtitles" src={r.vtt_url} srcLang={r.target} label={viName(r.target)} default />}
      </video>
      <div className="actions wrap">
        <a className="btn danger-solid" href={r.url} download={`${name}__long-tieng.mp4`}>Tải video</a>
        <button className={'btn' + (subsOn ? ' on-green' : '')} onClick={() => setSubsOn(!subsOn)}>Phụ đề: {subsOn ? 'Bật' : 'Tắt'}</button>
        <a className="btn" href={r.srt_url} download={`${name}__${r.target}.srt`}>Tải phụ đề .srt</a>
        <button className="btn" onClick={reveal}>Mở thư mục</button>
        <span className="muted small">
          {r.orig_srt_url && <a href={r.orig_srt_url} download={`${name}__goc.srt`}>phụ đề gốc</a>}
          {r.voice_url && <> · <a href={r.voice_url} download={`${name}__giong.mp3`}>giọng MP3</a></>}
        </span>
      </div>
      {msg && <div className="error">{msg}</div>}
    </div>
  )
}

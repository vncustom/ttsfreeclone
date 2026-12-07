import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { PREVIEW_TEXT, fmtTime, groupOf, langLabel, modelLabel } from './util.js'

// ------------------------------------------------------------ voice catalog (cached)
const cache = { langs: null, voices: new Map(), version: 0 }
const getLangs = () => (cache.langs ??= api.languages())
const getStatus = () => api.status()  // not cached: quota state changes during the day
const getVoices = (lang) => {
  if (!cache.voices.has(lang)) cache.voices.set(lang, api.voices(lang))
  return cache.voices.get(lang)
}
/** Call after creating/deleting a voice so every picker reloads. */
export function invalidateVoices() {
  cache.voices.clear()
  cache.version++
  window.dispatchEvent(new Event('voices-changed'))
}

export const DEFAULT_VOICE = {
  lang: 'vi', voice_id: 'edge:vi-VN-HoaiMyNeural', voice_name: 'HoaiMy (Natural)',
  speed: 1, pitch: 0, volume: 100, style: '', model: '',
}

let previewAudio = null
export async function previewVoice(cfg, text) {
  const res = await api.tts({
    text: text || PREVIEW_TEXT[cfg.lang] || PREVIEW_TEXT.en,
    voice_id: cfg.voice_id, voice_name: cfg.voice_name, speed: cfg.speed, pitch: cfg.pitch,
    volume: cfg.volume, style: cfg.style, model: cfg.model, preview: true, sample: !text,
  })
  previewAudio?.pause()
  previewAudio = new Audio(res.items[0].url)
  previewAudio.play()
}

/** Compact voice chooser used by every tool. value = DEFAULT_VOICE-shaped object. */
export function VoicePicker({ value, onChange, compact = false, label }) {
  const [langs, setLangs] = useState([])
  const [voices, setVoices] = useState([])
  const [models, setModels] = useState([])
  const [status, setStatus] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState(!compact)
  const [version, setVersion] = useState(cache.version)

  useEffect(() => {
    getLangs().then(setLangs).catch(() => {})
    getStatus().then((s) => { setModels(s.gemini_models || []); setStatus(s) }).catch(() => {})
    const on = () => setVersion(cache.version)
    window.addEventListener('voices-changed', on)
    return () => window.removeEventListener('voices-changed', on)
  }, [])
  useEffect(() => {
    getVoices(value.lang).then((vs) => {
      setVoices(vs)
      if (!vs.some((v) => v.id === value.voice_id)) {
        const v = vs.find((x) => x.lang !== '*') || vs[0]
        if (v) onChange({ ...value, voice_id: v.id, voice_name: v.name })
      }
    }).catch(() => setVoices([]))
  }, [value.lang, version])

  const set = (patch) => onChange({ ...value, ...patch })
  const isGemini = value.voice_id.startsWith('gemini')
  const groups = []
  for (const v of voices) {
    const g = groupOf(v)
    if (!groups.length || groups[groups.length - 1].name !== g) groups.push({ name: g, items: [] })
    groups[groups.length - 1].items.push(v)
  }

  async function play() {
    setErr('')
    setBusy(true)
    try { await previewVoice(value) } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <div className={'vp' + (compact ? ' compact' : '')}>
      {label && <div className="vp-label">{label}</div>}
      <div className="vp-row">
        <select className="vp-lang" value={value.lang} onChange={(e) => set({ lang: e.target.value })} title="Ngôn ngữ">
          {langs.map((l) => <option key={l.code} value={l.code}>{langLabel(l.code)}</option>)}
        </select>
        <select className="vp-voice" value={value.voice_id} title={value.voice_id}
          onChange={(e) => set({ voice_id: e.target.value, voice_name: voices.find((v) => v.id === e.target.value)?.name || '' })}>
          {groups.map((g) => (
            <optgroup key={g.name} label={g.name}>
              {g.items.map((v) => <option key={v.id} value={v.id}>{v.name}{v.locale !== '*' && v.provider === 'azure' ? ` · ${v.locale}` : ''}</option>)}
            </optgroup>
          ))}
        </select>
        <button className="btn tiny" disabled={busy} onClick={play} title="Nghe thử">{busy ? '…' : '▶'}</button>
        {compact && <button className="btn tiny" onClick={() => setOpen(!open)} title="Tốc độ, cao độ…">⚙</button>}
      </div>
      {open && (
        <div className="vp-cfg">
          <label>Tốc độ <b>{value.speed.toFixed(1)}x</b>
            <input type="range" min="0.5" max="2" step="0.1" value={value.speed} onChange={(e) => set({ speed: +e.target.value })} />
          </label>
          {!isGemini && (
            <label>Cao độ <b>{value.pitch}Hz</b>
              <input type="range" min="-50" max="50" step="1" value={value.pitch} onChange={(e) => set({ pitch: +e.target.value })} />
            </label>
          )}
          <label>Âm lượng <b>{value.volume}%</b>
            <input type="range" min="0" max="200" step="5" value={value.volume} onChange={(e) => set({ volume: +e.target.value })} />
          </label>
          {isGemini && <>
            <label>Model
              <select value={value.model || models[0]?.id || ''} onChange={(e) => set({ model: e.target.value })}>
                {models.map((m) => <option key={m.id} value={m.id}>{modelLabel(m, status)}</option>)}
              </select>
            </label>
            <label className="wide">Phong cách
              <input type="text" placeholder="VD: vui vẻ, hào hứng" value={value.style} onChange={(e) => set({ style: e.target.value })} />
            </label>
          </>}
        </div>
      )}
      {err && <div className="error small">{err}</div>}
    </div>
  )
}

/** Strip the UI-only `lang` before sending a voice to the API. */
export const voiceCfg = ({ lang, ...rest }) => rest

// ------------------------------------------------------------ background jobs
export function useJob() {
  const [job, setJob] = useState(null)
  const [error, setError] = useState('')
  const alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])

  async function start(promise) {
    setError('')
    setJob({ status: 'starting', done: 0, total: 0, message: 'Đang gửi…' })
    try {
      const { job_id } = await promise
      for (;;) {
        if (!alive.current) return
        const j = await api.job(job_id)
        setJob(j)
        if (j.status !== 'running') {
          if (j.status === 'error') setError(j.error)
          return j
        }
        await new Promise((r) => setTimeout(r, 800))
      }
    } catch (e) {
      setError(e.message)
      setJob(null)
    }
  }
  const busy = job && (job.status === 'starting' || job.status === 'running')
  return { job, error, busy, start }
}

export function JobStatus({ job, error, children, filename }) {
  if (error) return <div className="error">{error}</div>
  if (!job) return null
  if (job.status !== 'done') {
    const pct = job.total ? Math.round((job.done / job.total) * 100) : 0
    return (
      <div className="job">
        <div className="row"><span className="spinner" /> <span>{job.message || 'Đang xử lý…'}</span>
          {job.total > 0 && <span className="muted small" style={{ marginLeft: 'auto' }}>{job.done}/{job.total}</span>}</div>
        <div className="bar"><div style={{ width: pct + '%' }} /></div>
      </div>
    )
  }
  const r = job.result
  return (
    <div className="job done">
      <div className="row">
        <b>✅ Hoàn tất</b>
        <span className="muted small">Thời lượng {fmtTime(r.duration)}</span>
      </div>
      <div className="row">
        <audio controls src={r.url} style={{ flex: 1 }} />
        <a className="btn" href={r.url} download={filename || true}>⬇ Tải MP3</a>
      </div>
      {children}
    </div>
  )
}

/** Which Gemini/Gemma models answered: groups = [[label, [{model, count}]], ...]. */
export function ModelsLine({ groups }) {
  const parts = (groups || []).filter(([, list]) => list?.length)
  if (!parts.length) return null
  const first = (l) => l === 'Nghe chép' ? '' : 'gemini-flash-lite-latest'
  return (
    <div className="models-line small muted" title="Model đã trả lời; khác model đầu tiên nghĩa là đã chuyển sang dự phòng">
      🤖 {parts.map(([label, list], i) => (
        <span key={label}>{i > 0 && ' · '}{label}: {list.map((m, j) => (
          <span key={m.model}>{j > 0 && ', '}
            <code className={first(label) && m.model !== first(label) ? 'fallback' : ''}>{m.model}</code>
            {list.length > 1 || m.count > 1 ? ` ×${m.count}` : ''}
          </span>
        ))}</span>
      ))}
    </div>
  )
}

export function PageHeader({ title, subtitle }) {
  return (
    <section className="hero small-hero">
      <h1>{title}</h1>
      {subtitle && <p>{subtitle}</p>}
    </section>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { DEFAULT_VOICE, PageHeader, VoicePicker, useJob, voiceCfg } from '../components.jsx'
import { estimateSeconds, fmtTime, loadJSON, saveJSON } from '../util.js'

const DEFAULT_OPTS = {
  aspect: '16:9', fit: 'blur', kenburns: true, transition: 0.5, pad: 0.6, music_volume: 0.12,
  subtitles: true, sub_size: 100, sub_color: '#FFFFFF', sub_outline: 1, sub_outline_color: '#000000',
  sub_shadow: 0, sub_bold: true, sub_box: false, sub_box_opacity: 60, sub_position: 'bottom',
}

const SUB_PRESETS = [
  { name: 'Viền mảnh', v: { sub_color: '#FFFFFF', sub_outline: 1, sub_outline_color: '#000000', sub_shadow: 0, sub_box: false } },
  { name: 'Viền dày', v: { sub_color: '#FFFFFF', sub_outline: 2.5, sub_outline_color: '#000000', sub_shadow: 1, sub_box: false } },
  { name: 'Không viền, đổ bóng', v: { sub_color: '#FFFFFF', sub_outline: 0, sub_shadow: 1.5, sub_box: false } },
  { name: 'Hộp nền tối', v: { sub_color: '#FFFFFF', sub_outline: 1, sub_outline_color: '#000000', sub_box: true, sub_box_opacity: 60 } },
  { name: 'Vàng kiểu phim', v: { sub_color: '#FFE14D', sub_outline: 1.2, sub_outline_color: '#000000', sub_shadow: 0.5, sub_box: false } },
]

// Live preview: video font 18 units at 1080p ≈ 3.75 px per unit; preview text is drawn at ~26 px.
function SubStyle({ opts, setOpt }) {
  const unit = 26 / 18
  const hexA = (hex, op) => hex + Math.round(op * 2.55).toString(16).padStart(2, '0')
  const pv = {
    color: opts.sub_color, fontWeight: opts.sub_bold ? 700 : 400,
    fontSize: 26 * opts.sub_size / 100,
    WebkitTextStroke: !opts.sub_box && opts.sub_outline > 0 ? `${opts.sub_outline * unit * 2}px ${opts.sub_outline_color}` : undefined,
    paintOrder: 'stroke fill',
    textShadow: !opts.sub_box && opts.sub_shadow > 0 ? `${opts.sub_shadow * unit}px ${opts.sub_shadow * unit}px 0 rgba(0,0,0,.5)` : undefined,
    background: opts.sub_box ? hexA(opts.sub_outline_color, opts.sub_box_opacity) : undefined,
    padding: opts.sub_box ? `${Math.max(opts.sub_outline, 0.6) * unit}px ${Math.max(opts.sub_outline, 0.6) * unit * 1.5}px` : undefined,
  }
  const just = { top: 'flex-start', middle: 'center', bottom: 'flex-end' }[opts.sub_position]
  return (
    <div className="sub-style">
      <h4>Kiểu chữ phụ đề</h4>
      <div className="row wrap">
        {SUB_PRESETS.map((p) => <button key={p.name} className="btn tiny" onClick={() => setOpt(p.v)}>{p.name}</button>)}
      </div>
      <div className="sub-preview" style={{ justifyContent: just }}>
        <span style={pv}>Đây là dòng phụ đề mẫu – Gemini Omni</span>
      </div>
      <div className="form-grid">
        <label>Cỡ chữ <b>{opts.sub_size}%</b>
          <input type="range" min="50" max="200" step="10" value={opts.sub_size} onChange={(e) => setOpt({ sub_size: +e.target.value })} />
        </label>
        <label>Vị trí
          <select value={opts.sub_position} onChange={(e) => setOpt({ sub_position: e.target.value })}>
            <option value="bottom">Dưới</option>
            <option value="middle">Giữa</option>
            <option value="top">Trên</option>
          </select>
        </label>
        <label className="row small" style={{ fontWeight: 400 }}>
          <input type="checkbox" checked={opts.sub_bold} onChange={(e) => setOpt({ sub_bold: e.target.checked })} /> Chữ đậm
        </label>
        <label className="row small" style={{ fontWeight: 400 }}>
          Màu chữ <input type="color" value={opts.sub_color} onChange={(e) => setOpt({ sub_color: e.target.value.toUpperCase() })} />
        </label>
        <label className="row small" style={{ fontWeight: 400 }}>
          {opts.sub_box ? 'Màu hộp' : 'Màu viền'} <input type="color" value={opts.sub_outline_color} onChange={(e) => setOpt({ sub_outline_color: e.target.value.toUpperCase() })} />
        </label>
        <label className="row small" style={{ fontWeight: 400 }}>
          <input type="checkbox" checked={opts.sub_box} onChange={(e) => setOpt({ sub_box: e.target.checked })} /> Hộp nền sau chữ
        </label>
        <label>{opts.sub_box ? 'Lề hộp' : 'Độ dày viền'} <b>{opts.sub_outline === 0 && !opts.sub_box ? 'không viền' : opts.sub_outline}</b>
          <input type="range" min="0" max="5" step="0.1" value={opts.sub_outline} onChange={(e) => setOpt({ sub_outline: +e.target.value })} />
        </label>
        {opts.sub_box
          ? <label>Độ đậm hộp <b>{opts.sub_box_opacity}%</b>
              <input type="range" min="10" max="100" step="5" value={opts.sub_box_opacity} onChange={(e) => setOpt({ sub_box_opacity: +e.target.value })} />
            </label>
          : <label>Đổ bóng <b>{opts.sub_shadow === 0 ? 'tắt' : opts.sub_shadow}</b>
              <input type="range" min="0" max="4" step="0.5" value={opts.sub_shadow} onChange={(e) => setOpt({ sub_shadow: +e.target.value })} />
            </label>}
      </div>
    </div>
  )
}
let nextId = 1
const newScene = (file = null, text = '', voice = '') => ({ id: nextId++, file, url: file ? URL.createObjectURL(file) : '', text, duration: 4, voice })

const TEXT_FROM = [
  ['notes', 'Ghi chú diễn giả (speaker notes)'],
  ['text', 'Chữ trên slide/trang'],
  ['none', 'Để trống, tự nhập sau'],
]

/** PDF / PowerPoint → one scene per page, narration from the notes or the page text. */
function ImportDeck({ onScenes }) {
  const [from, setFrom] = useState(() => loadJSON('slides:import-from', 'notes'))
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  async function run(file) {
    setBusy(true); setErr(''); setMsg(`Đang chuyển ${file.name} thành ảnh…`)
    try {
      const res = await api.slidesImport(file)
      const base = file.name.replace(/\.[^.]+$/, '')
      const scenes = await Promise.all(res.pages.map(async (p) => {
        const blob = await (await fetch(p.url)).blob()
        const img = new File([blob], `${base}-${p.name}`, { type: 'image/png' })
        const text = from === 'notes' ? p.notes : from === 'text' ? p.text.replace(/\n/g, '. ').replace(/([.!?…:])\./g, '$1') : ''
        return newScene(img, text)
      }))
      onScenes(scenes)
      const withNotes = res.pages.filter((p) => p.notes).length
      setMsg(`Đã thêm ${scenes.length} cảnh (xuất bằng ${res.via})` +
        (from === 'notes' ? ` · ${withNotes}/${scenes.length} slide có ghi chú` : ''))
    } catch (e) {
      setErr(e.message); setMsg('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="import-deck">
      <label className={'btn tiny' + (busy ? ' disabled' : '')}>
        {busy ? <><span className="spinner" /> Đang nhập…</> : '📄 Nhập PDF / PowerPoint'}
        <input type="file" hidden disabled={busy} accept=".pdf,.pptx,.ppt,.pps,.ppsx,.odp"
          onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; if (f) run(f) }} />
      </label>
      <label className="row small">Lời đọc lấy từ
        <select value={from} onChange={(e) => { setFrom(e.target.value); saveJSON('slides:import-from', e.target.value) }}>
          {TEXT_FROM.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      {msg && <span className="muted small">{msg}</span>}
      {err && <div className="error">{err}</div>}
    </div>
  )
}

export default function SlideshowPage() {
  const [scenes, setScenes] = useState([])
  const [voice, setVoiceState] = useState(() => loadJSON('slides:voice', DEFAULT_VOICE))
  const [opts, setOptsState] = useState(() => ({ ...DEFAULT_OPTS, ...loadJSON('slides:opts', {}) }))
  const [music, setMusic] = useState(null)
  // extra voices: [{ key, name, voice }]; a scene's voice '' means the main voice
  const [extras, setExtrasState] = useState(() => loadJSON('slides:voices', []))
  const setExtras = (fn) => setExtrasState((x) => { const n = typeof fn === 'function' ? fn(x) : fn; saveJSON('slides:voices', n); return n })
  const [script, setScript] = useState('')
  const [showScript, setShowScript] = useState(false)
  const { job, error, busy, start } = useJob()
  const replaceFor = useRef(null)
  const replaceInput = useRef(null)

  const setVoice = (v) => { setVoiceState(v); saveJSON('slides:voice', v) }
  const setOpt = (patch) => setOptsState((o) => { const n = { ...o, ...patch }; saveJSON('slides:opts', n); return n })
  const setScene = (id, patch) => setScenes((ss) => ss.map((s) => (s.id === id ? { ...s, ...patch } : s)))

  useEffect(() => () => scenes.forEach((s) => s.url && URL.revokeObjectURL(s.url)), [])  // eslint-disable-line

  function addImages(files) {
    const imgs = [...files].filter((f) => f.type.startsWith('image/'))
    imgs.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
    if (imgs.length) setScenes((ss) => [...ss, ...imgs.map((f) => newScene(f))])
  }
  function move(i, d) {
    setScenes((ss) => {
      const j = i + d
      if (j < 0 || j >= ss.length) return ss
      const n = [...ss];
      [n[i], n[j]] = [n[j], n[i]]
      return n
    })
  }
  function applyScript() {
    // "Tên giọng: lời" at the start of a paragraph picks that voice for the scene
    const byName = new Map(extras.map((x) => [x.name.trim().toLowerCase(), x.key]))
    const paras = script.split(/\n\s*\n/).map((p) => p.replace(/\s+/g, ' ').trim()).filter(Boolean).map((p) => {
      const m = p.match(/^([^:：]{1,30})[:：]\s*(.+)$/)
      const who = m ? m[1].trim().toLowerCase() : ''
      if (m && byName.has(who)) return { text: m[2], voice: byName.get(who) }
      if (m && /^(giọng chính|chính|main)$/.test(who)) return { text: m[2], voice: '' }
      return { text: p, voice: null }
    })
    if (!paras.length) return
    setScenes((ss) => {
      const n = ss.map((s, i) => (i < paras.length ? { ...s, text: paras[i].text, voice: paras[i].voice ?? s.voice } : s))
      // more paragraphs than images: new scenes reuse the last image
      const last = n[n.length - 1]
      for (let i = ss.length; i < paras.length; i++) {
        n.push({ ...newScene(), file: last?.file || null, url: last?.url || '', text: paras[i].text, voice: paras[i].voice ?? '' })
      }
      return n
    })
    setShowScript(false)
  }
  function addExtra() {
    const used = new Set(extras.map((x) => x.key))
    let k = 2
    while (used.has('v' + k)) k++
    setExtras((x) => [...x, { key: 'v' + k, name: 'Giọng ' + k, voice: { ...voice } }])
  }
  function removeExtra(key) {
    setExtras((x) => x.filter((e) => e.key !== key))
    setScenes((ss) => ss.map((s) => (s.voice === key ? { ...s, voice: '' } : s)))
  }

  function generate() {
    const files = []
    const index = new Map()
    for (const s of scenes) if (s.file && !index.has(s.file)) { index.set(s.file, files.length); files.push(s.file) }
    start(api.slideshow({
      images: files,
      music,
      scenes: scenes.map((s) => ({ image: s.file ? index.get(s.file) : -1, text: s.text, duration: s.duration,
        voice: extras.some((x) => x.key === s.voice) ? s.voice : '' })),
      voice: voiceCfg(voice),
      voices: Object.fromEntries(extras.filter((x) => scenes.some((s) => s.voice === x.key)).map((x) => [x.key, voiceCfg(x.voice)])),
      options: opts,
    }))
  }

  const chars = scenes.reduce((n, s) => n + s.text.length, 0)
  const estimate = scenes.reduce((t, s) => t + (s.text.trim() ? estimateSeconds(s.text.length) / voice.speed + opts.pad + 0.3 : s.duration), 0)
  const r = job?.status === 'done' ? job.result : null
  const pct = job?.total ? Math.round((job.done / job.total) * 100) : 0

  return (
    <>
      <PageHeader title="Ảnh → Video" subtitle="Ghép ảnh với giọng đọc thành video: mỗi cảnh một ảnh và một đoạn lời, phụ đề khớp từng câu, hiệu ứng zoom và chuyển cảnh. Hợp cho TikTok/Reels, bài giảng, review." />

      <div className="card section">
        <h3><span className="step">1</span> Cảnh {scenes.length > 0 && <span className="pill">{scenes.length} cảnh · {chars.toLocaleString('vi')} ký tự · ~{fmtTime(estimate)}</span>}</h3>
        <label className="dropzone slim" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); addImages(e.dataTransfer.files) }}>
          <input type="file" accept="image/*" multiple hidden onChange={(e) => { addImages(e.target.files); e.target.value = '' }} />
          <div>🖼️ <b>Thêm ảnh</b> (chọn nhiều ảnh, mỗi ảnh thành một cảnh, xếp theo tên file) hoặc kéo thả vào đây</div>
        </label>
        <div className="row">
          <button className="btn tiny" onClick={() => setScenes((ss) => [...ss, newScene()])}>＋ Cảnh không ảnh</button>
          <button className="btn tiny" onClick={() => setShowScript(!showScript)}>📝 Dán kịch bản</button>
          <ImportDeck onScenes={(n) => setScenes((ss) => [...ss, ...n])} />
          {scenes.length > 0 && <button className="btn tiny" onClick={() => confirm('Xoá tất cả cảnh?') && setScenes([])}>🗑 Xoá hết</button>}
        </div>
        {showScript && (
          <div className="script-box">
            <textarea rows={8} value={script} onChange={(e) => setScript(e.target.value)}
              placeholder={'Mỗi đoạn (cách nhau một dòng trống) là lời của một cảnh, theo thứ tự.\n\nĐoạn 1 cho cảnh 1…\n\nĐoạn 2 cho cảnh 2…' +
                (extras.length ? `\n\n${extras[0].name}: đoạn bắt đầu bằng tên giọng và dấu hai chấm sẽ đọc bằng giọng đó` : '')} />
            <button className="btn primary tiny" onClick={applyScript} disabled={!script.trim()}>Điền vào các cảnh</button>
          </div>
        )}

        <input ref={replaceInput} type="file" accept="image/*" hidden onChange={(e) => {
          const f = e.target.files[0]
          if (f && replaceFor.current) setScene(replaceFor.current, { file: f, url: URL.createObjectURL(f) })
          e.target.value = ''
        }} />
        <div className="scenes">
          {scenes.map((s, i) => (
            <div key={s.id} className="scene">
              <div className="scene-thumb" style={{ aspectRatio: opts.aspect.replace(':', '/') }}
                onClick={() => { replaceFor.current = s.id; replaceInput.current.click() }} title="Đổi ảnh">
                {s.url ? <img src={s.url} alt="" /> : <span className="muted small">Không ảnh<br />(nhấn để chọn)</span>}
                <span className="scene-no">{i + 1}</span>
              </div>
              <div className="scene-body">
                <textarea rows={3} value={s.text} placeholder="Lời đọc cho cảnh này (để trống = cảnh im lặng)"
                  onChange={(e) => setScene(s.id, { text: e.target.value })} />
                <div className="row small">
                  {!s.text.trim() && <label className="row">Thời lượng
                    <input type="number" min="1" max="60" step="0.5" value={s.duration} style={{ width: 64 }}
                      onChange={(e) => setScene(s.id, { duration: Math.max(1, Math.min(60, +e.target.value || 4)) })} /> giây</label>}
                  {extras.length > 0 && (
                    <select className="scene-voice" value={extras.some((x) => x.key === s.voice) ? s.voice : ''} title="Giọng đọc của cảnh"
                      onChange={(e) => setScene(s.id, { voice: e.target.value })}>
                      <option value="">🎙 Giọng chính</option>
                      {extras.map((x) => <option key={x.key} value={x.key}>🎙 {x.name}</option>)}
                    </select>
                  )}
                  <span className="muted">{s.text.length} ký tự</span>
                  <span style={{ marginLeft: 'auto' }} />
                  <button className="btn tiny" onClick={() => move(i, -1)} disabled={i === 0} title="Lên">↑</button>
                  <button className="btn tiny" onClick={() => move(i, 1)} disabled={i === scenes.length - 1} title="Xuống">↓</button>
                  <button className="btn tiny" onClick={() => setScenes((ss) => ss.filter((x) => x.id !== s.id))} title="Xoá cảnh">✕</button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card section">
        <h3><span className="step">2</span> Giọng đọc</h3>
        <VoicePicker label={extras.length ? 'Giọng chính' : undefined} value={voice} onChange={setVoice} />
        {extras.map((x) => (
          <div key={x.key} className="speaker">
            <input className="speaker-name" value={x.name} title="Tên giọng (dùng trong kịch bản dạng  Tên: lời)"
              onChange={(e) => setExtras((xs) => xs.map((y) => (y.key === x.key ? { ...y, name: e.target.value } : y)))} />
            <VoicePicker compact value={x.voice} onChange={(v) => setExtras((xs) => xs.map((y) => (y.key === x.key ? { ...y, voice: v } : y)))} />
            <span className="muted small nowrap">{scenes.filter((s) => s.voice === x.key).length} cảnh</span>
            <button className="btn tiny danger" title="Xoá giọng" onClick={() => removeExtra(x.key)}>🗑</button>
          </div>
        ))}
        <div className="row">
          <button className="btn tiny" onClick={addExtra}>＋ Thêm giọng</button>
          <span className="muted small">Nhiều giọng trong một video: thêm giọng rồi chọn giọng cho từng cảnh.</span>
        </div>
      </div>

      <div className="card section">
        <h3><span className="step">3</span> Khung hình & hiệu ứng</h3>
        <div className="form-grid">
          <label>Khung hình
            <select value={opts.aspect} onChange={(e) => setOpt({ aspect: e.target.value })}>
              <option value="16:9">16:9 ngang · YouTube (1920×1080)</option>
              <option value="9:16">9:16 dọc · TikTok/Reels/Shorts (1080×1920)</option>
              <option value="1:1">1:1 vuông · Facebook/Instagram (1080×1080)</option>
            </select>
          </label>
          <label>Ảnh lệch khung
            <select value={opts.fit} onChange={(e) => setOpt({ fit: e.target.value })}>
              <option value="blur">Nền mờ (giữ trọn ảnh)</option>
              <option value="cover">Cắt cho đầy khung</option>
              <option value="contain">Viền đen</option>
            </select>
          </label>
          <label>Chuyển cảnh
            <select value={opts.transition} onChange={(e) => setOpt({ transition: +e.target.value })}>
              <option value={0}>Cắt thẳng</option>
              <option value={0.3}>Mờ dần nhanh (0,3s)</option>
              <option value={0.5}>Mờ dần (0,5s)</option>
              <option value={1}>Mờ dần chậm (1s)</option>
            </select>
          </label>
          <label className="row small" style={{ fontWeight: 400 }}>
            <input type="checkbox" checked={opts.kenburns} onChange={(e) => setOpt({ kenburns: e.target.checked })} />
            Hiệu ứng zoom chậm (Ken Burns)
          </label>
          <label className="row small" style={{ fontWeight: 400 }}>
            <input type="checkbox" checked={opts.subtitles} onChange={(e) => setOpt({ subtitles: e.target.checked })} />
            In phụ đề lên video
          </label>
          <label>Nghỉ sau mỗi cảnh <b>{opts.pad.toFixed(1)}s</b>
            <input type="range" min="0" max="3" step="0.1" value={opts.pad} onChange={(e) => setOpt({ pad: +e.target.value })} />
          </label>
        </div>
        {opts.subtitles && <SubStyle opts={opts} setOpt={setOpt} />}
        <div className="form-grid">
          <div className="col" style={{ gridColumn: 'span 2' }}>Nhạc nền (tuỳ chọn, tự lặp lại và nhỏ dần ở cuối)
            <div className="row">
              <label className="btn tiny">🎵 {music ? music.name : 'Chọn file nhạc'}
                <input type="file" accept="audio/*" hidden onChange={(e) => { setMusic(e.target.files[0] || null); e.target.value = '' }} />
              </label>
              {music && <button className="btn tiny" onClick={() => setMusic(null)}>✕</button>}
            </div>
          </div>
          {music && <label>Âm lượng nhạc <b>{Math.round(opts.music_volume * 100)}%</b>
            <input type="range" min="0" max="0.5" step="0.02" value={opts.music_volume} onChange={(e) => setOpt({ music_volume: +e.target.value })} />
          </label>}
        </div>
      </div>

      <div className="card section">
        <h3><span className="step">4</span> Xuất video</h3>
        <div className="actions">
          <button className="btn primary" disabled={!scenes.length || busy} onClick={generate}>{busy ? 'Đang dựng…' : '🎬 Tạo video'}</button>
        </div>
        {error && <div className="error">{error}</div>}
        {job && job.status !== 'done' && !error && (
          <div className="job">
            <div className="row"><span className="spinner" /> <span>{job.message || 'Đang xử lý…'}</span>
              <span className="muted small" style={{ marginLeft: 'auto' }}>{pct}%</span></div>
            <div className="bar"><div style={{ width: pct + '%' }} /></div>
          </div>
        )}
        {r && (
          <div className="job done">
            <div className="row"><b>✅ Video đã sẵn sàng</b>
              <span className="muted small">{r.scenes} cảnh · {fmtTime(r.duration)} · {(r.size / 1048576).toFixed(1)} MB</span></div>
            <video className={'media-preview' + (opts.aspect === '9:16' ? ' tall' : '')} src={r.url} controls />
            <div className="row wrap">
              <a className="btn primary" href={r.url} download="video.mp4">⬇ Tải MP4</a>
              {r.srt_url && <a className="btn" href={r.srt_url} download="video.srt">⬇ Phụ đề SRT</a>}
              <a className="btn" href={r.voice_url} download="giong-doc.mp3">⬇ Giọng đọc MP3</a>
            </div>
          </div>
        )}
      </div>
    </>
  )
}

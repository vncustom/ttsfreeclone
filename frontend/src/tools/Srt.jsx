import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { DubStep, takeSrt } from './Subtitles.jsx'
import { DEFAULT_VOICE, JobStatus, PageHeader, VoicePicker, useJob, voiceCfg } from '../components.jsx'
import { loadJSON, saveJSON } from '../util.js'

const SAMPLE = `1
00:00:00,500 --> 00:00:03,000
[A] Xin chào, chào mừng các bạn quay trở lại kênh.

2
00:00:03,400 --> 00:00:06,500
[B] Hôm nay chúng ta sẽ cùng tìm hiểu cách lồng tiếng tự động.

3
00:00:07,000 --> 00:00:09,000
Bắt đầu thôi!
`

const fmt = (t) => {
  const ms = Math.round((t % 1) * 1000), s = Math.floor(t) % 60, m = Math.floor(t / 60) % 60, h = Math.floor(t / 3600)
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')},${String(ms).padStart(3, '0')}`
}

export default function SrtPage() {
  const [source, setSource] = useState('upload')
  const [raw, setRaw] = useState('')
  const [fileName, setFileName] = useState('')
  const [cues, setCues] = useState([])
  const [speakers, setSpeakers] = useState([])
  const [defVoice, setDefVoiceState] = useState(() => loadJSON('srt:voice', DEFAULT_VOICE))
  const [spkVoices, setSpkVoices] = useState({})
  const [fit, setFit] = useState(true)
  const [maxSpeed, setMaxSpeed] = useState(2)
  const [err, setErr] = useState('')
  const { job, error, busy, start } = useJob()

  const setDefVoice = (v) => { setDefVoiceState(v); saveJSON('srt:voice', v) }

  useEffect(() => {
    const h = takeSrt('srt')
    if (h) { setSource('paste'); setRaw(h.srt); setFileName(h.name ? h.name + '.srt' : ''); parse(h.srt) }
  }, [])

  async function parse(text) {
    setErr('')
    try {
      const r = await api.srtParse(text)
      setCues(r.cues)
      setSpeakers(r.speakers)
      setSpkVoices((old) => Object.fromEntries(r.speakers.map((s, i) => [s, old[s] || (i % 2 ? { ...DEFAULT_VOICE, voice_id: 'edge:vi-VN-NamMinhNeural', voice_name: 'NamMinh (Natural)' } : defVoice)])))
    } catch (e) {
      setErr(e.message)
      setCues([])
    }
  }

  async function onFile(f) {
    if (!f) return
    if (f.size > 5 * 1024 * 1024) return setErr('File quá lớn (tối đa 5 MB)')
    setFileName(f.name)
    const text = await f.text()
    setRaw(text)
    parse(text)
  }

  const setCue = (i, patch) => setCues(cues.map((c, j) => (j === i ? { ...c, ...patch } : c)))
  const base = fileName.replace(/\.[^.]+$/, '') || 'phu-de'

  function generate() {
    start(api.srtTts({
      cues: cues.map(({ start, end, text, speaker }) => ({ start, end, text, speaker })),
      default_voice: voiceCfg(defVoice),
      speaker_voices: Object.fromEntries(Object.entries(spkVoices).map(([k, v]) => [k, voiceCfg(v)])),
      fit, max_speed: maxSpeed,
    }))
  }

  return (
    <>
      <PageHeader title="SRT → Giọng nói" subtitle="Lồng tiếng file phụ đề: giọng đọc bám theo mốc thời gian, tự tăng tốc khi câu dài hơn khoảng trống. Có thể ghép thẳng vào video gốc." />

      <div className="card section">
        <h3><span className="step">1</span> Nguồn</h3>
        <div className="seg">
          <button className={source === 'upload' ? 'on' : ''} onClick={() => setSource('upload')}>Tải file SRT</button>
          <button className={source === 'paste' ? 'on' : ''} onClick={() => setSource('paste')}>Dán SRT</button>
        </div>
        {source === 'upload' ? (
          <label className="dropzone" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files[0]) }}>
            <input type="file" accept=".srt,.txt" hidden onChange={(e) => onFile(e.target.files[0])} />
            <div className="dz-icon">🎬</div>
            <div><b>Nhấn để tải lên</b> hoặc kéo thả file .srt</div>
            {fileName && <div className="muted small">{fileName}</div>}
          </label>
        ) : (
          <>
            <textarea className="mono" rows={9} value={raw} onChange={(e) => setRaw(e.target.value)} placeholder="Dán nội dung SRT vào đây" />
            <div className="row">
              <button className="btn tiny" onClick={() => { setRaw(SAMPLE); parse(SAMPLE) }}>Dùng mẫu</button>
              <button className="btn primary tiny" onClick={() => parse(raw)} disabled={!raw.trim()}>Phân tích</button>
            </div>
          </>
        )}
        <div className="muted small">Mẹo: đánh dấu người nói bằng <code>[A]</code>, <code>[B]</code>… ở đầu câu để gán mỗi người một giọng.</div>
        {err && <div className="error">{err}</div>}
      </div>

      {cues.length > 0 && <>
        <div className="card section">
          <h3><span className="step">2</span> Nội dung <span className="pill">{cues.length} block</span></h3>
          <div className="cue-table">
            {cues.slice(0, 500).map((c, i) => (
              <div key={i} className="cue">
                <span className="cue-time mono">{fmt(c.start)}<br />{fmt(c.end)}</span>
                <input className="cue-spk" value={c.speaker} placeholder="—" onChange={(e) => setCue(i, { speaker: e.target.value })} title="Người nói" />
                <input className="cue-text" value={c.text} onChange={(e) => setCue(i, { text: e.target.value })} />
              </div>
            ))}
            {cues.length > 500 && <div className="muted small">… chỉ hiển thị 500 block đầu để sửa, toàn bộ {cues.length} block vẫn được tạo giọng.</div>}
          </div>
        </div>

        <div className="card section">
          <h3><span className="step">3</span> Giọng đọc</h3>
          <VoicePicker label="Giọng mặc định (block không có người nói)" value={defVoice} onChange={setDefVoice} />
          {speakers.map((s) => (
            <VoicePicker key={s} compact label={`Người nói [${s}]`} value={spkVoices[s] || defVoice}
              onChange={(v) => setSpkVoices({ ...spkVoices, [s]: v })} />
          ))}
        </div>

        <div className="card section">
          <h3><span className="step">4</span> Tạo audio</h3>
          <label className="row small"><input type="checkbox" checked={fit} onChange={(e) => setFit(e.target.checked)} />
            Tự tăng tốc câu dài cho khớp timeline (giọng Azure; giọng Gemini sẽ được đẩy lùi nếu tràn)</label>
          {fit && <label className="row small">Tốc độ tối đa <b>{maxSpeed.toFixed(1)}x</b>
            <input type="range" min="1" max="3" step="0.1" value={maxSpeed} onChange={(e) => setMaxSpeed(+e.target.value)} />
          </label>}
          <div className="actions">
            <button className="btn primary" disabled={busy} onClick={generate}>{busy ? 'Đang tạo…' : '✨ Tạo audio theo phụ đề'}</button>
          </div>
          <JobStatus job={job} error={error} filename={`${base}.mp3`}>
            {job?.result && (
              <div className="muted small">
                {job.result.cues} block · {job.result.sped_up} block được tăng tốc · {job.result.late} block phải lùi so với mốc gốc
              </div>
            )}
          </JobStatus>
        </div>

        {job?.status === 'done' && job.result && <DubStep audioUrl={job.result.url} cues={cues} base={base} />}
      </>}
    </>
  )
}

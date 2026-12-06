import { useRef, useState } from 'react'
import { api } from '../api.js'
import { DEFAULT_VOICE, JobStatus, PageHeader, VoicePicker, useJob, voiceCfg } from '../components.jsx'
import { loadJSON, saveJSON } from '../util.js'

const SAMPLE = `<speak>
  Xin chào <break time="500ms"/> Chào mừng bạn đến với TTS Forge.
  <p>
    Bạn có thể đọc <prosody rate="slow">thật chậm rãi</prosody>,
    hoặc <prosody rate="fast" pitch="+8Hz">nhanh và cao giọng hơn</prosody>.
  </p>
  <p>
    Số điện thoại: <say-as interpret-as="telephone">0912345678</say-as>.
    <sub alias="Tổ chức Y tế Thế giới">WHO</sub> vừa ra khuyến cáo mới.
    Điều này <emphasis level="strong">rất quan trọng</emphasis>.
  </p>
  <voice name="en-US-AriaNeural">And this sentence switches to an English voice.</voice>
</speak>`

// [label, before, after, title]: selected text is wrapped between before/after
const TOOLS = [
  ['⏸ Ngắt', '<break time="500ms"/>', '', 'Chèn khoảng nghỉ'],
  ['🐢 Chậm', '<prosody rate="slow">', '</prosody>', 'Đọc chậm đoạn đang chọn'],
  ['🐇 Nhanh', '<prosody rate="fast">', '</prosody>', 'Đọc nhanh đoạn đang chọn'],
  ['⬆ Cao giọng', '<prosody pitch="+10Hz">', '</prosody>', 'Tăng cao độ'],
  ['🔊 To', '<prosody volume="loud">', '</prosody>', 'Tăng âm lượng'],
  ['❗ Nhấn mạnh', '<emphasis level="strong">', '</emphasis>', 'Nhấn mạnh'],
  ['🔤 Đánh vần', '<say-as interpret-as="characters">', '</say-as>', 'Đọc từng ký tự'],
  ['🔁 Thay thế', '<sub alias="cách đọc">', '</sub>', 'Đọc theo alias thay vì chữ gốc'],
  ['¶ Đoạn', '<p>', '</p>', 'Đoạn văn (nghỉ trước và sau)'],
]

export default function SsmlPage() {
  const [ssml, setSsmlState] = useState(() => localStorage.getItem('ssml:text') || SAMPLE)
  const [voice, setVoiceState] = useState(() => loadJSON('ssml:voice', DEFAULT_VOICE))
  const [check, setCheck] = useState(null)
  const [err, setErr] = useState('')
  const ref = useRef(null)
  const { job, error, busy, start } = useJob()

  const setSsml = (v) => { setSsmlState(v); localStorage.setItem('ssml:text', v); setCheck(null) }
  const setVoice = (v) => { setVoiceState(v); saveJSON('ssml:voice', v) }

  function insert(before, after) {
    const ta = ref.current
    const { selectionStart: a, selectionEnd: b } = ta
    const next = ssml.slice(0, a) + before + ssml.slice(a, b) + after + ssml.slice(b)
    setSsml(next)
    requestAnimationFrame(() => {
      ta.focus()
      ta.selectionStart = a + before.length
      ta.selectionEnd = b + before.length
    })
  }

  async function doCheck() {
    setErr('')
    try { setCheck(await api.ssml({ ssml, voice: voiceCfg(voice), check_only: true })) } catch (e) { setErr(e.message); setCheck(null) }
  }

  return (
    <>
      <PageHeader title="TTS Forge SSML" subtitle="Viết SSML để kiểm soát khoảng nghỉ, tốc độ, cao độ, nhấn mạnh và đổi giọng trong cùng một đoạn." />
      <div className="tool-grid">
        <div className="card section">
          <div className="toolbar">
            {TOOLS.map(([l, b, a, t]) => <button key={l} className="btn tiny" title={t} onClick={() => insert(b, a)}>{l}</button>)}
            <button className="btn tiny" title="Đổi sang giọng đang chọn bên phải" onClick={() => insert(`<voice name="${voice.voice_id}">`, '</voice>')}>🎙 Đổi giọng</button>
          </div>
          <textarea ref={ref} className="mono ssml-editor" spellCheck={false} value={ssml} onChange={(e) => setSsml(e.target.value)} />
          <div className="row">
            <button className="btn tiny ghost" onClick={() => setSsml(SAMPLE)}>Khôi phục mẫu</button>
            <span className="muted small" style={{ marginLeft: 'auto' }}>{ssml.length.toLocaleString('vi-VN')} ký tự</span>
          </div>
          <details className="ssml-help">
            <summary>Các thẻ được hỗ trợ</summary>
            <ul className="small">
              <li><code>&lt;break time="500ms"/&gt;</code>, <code>strength="weak|medium|strong"</code></li>
              <li><code>&lt;prosody rate="slow|fast|1.2|+20%" pitch="+5Hz|-2st|high" volume="loud|+6dB|80"&gt;</code></li>
              <li><code>&lt;emphasis level="strong|moderate|reduced"&gt;</code></li>
              <li><code>&lt;say-as interpret-as="characters|digits|telephone"&gt;</code>, <code>&lt;sub alias="..."&gt;</code></li>
              <li><code>&lt;voice name="vi-VN-HoaiMyNeural | Kore | edge:…"&gt;</code>, <code>&lt;p&gt;</code>, <code>&lt;s&gt;</code></li>
              <li>Giọng Gemini không hỗ trợ cao độ; tốc độ chỉ là gợi ý.</li>
            </ul>
          </details>
        </div>

        <div className="card section side">
          <h3>Giọng mặc định</h3>
          <VoicePicker value={voice} onChange={setVoice} />
          <div className="muted small">Mã giọng: <code>{voice.voice_id}</code></div>
          <div className="actions">
            <button className="btn" onClick={doCheck}>🔍 Kiểm tra</button>
            <button className="btn primary" disabled={busy} onClick={() => { setErr(''); start(api.ssml({ ssml, voice: voiceCfg(voice) })) }}>
              {busy ? 'Đang tạo…' : '✨ Tạo audio'}
            </button>
          </div>
          {err && <div className="error">{err}</div>}
          {check && (
            <div className="plan">
              <div className="small"><b>Hợp lệ ✓</b> {check.segments} đoạn đọc · {check.breaks} khoảng nghỉ · {check.chars} ký tự</div>
              <ol className="plan-list">
                {check.plan.map((s, i) => s.type === 'break'
                  ? <li key={i} className="muted">⏸ nghỉ {s.ms} ms</li>
                  : <li key={i}><span className="muted small">[{s.voice.split(':')[1]} · {s.speed}x{s.pitch ? ` · ${s.pitch > 0 ? '+' : ''}${s.pitch}Hz` : ''}{s.volume !== 100 ? ` · ${s.volume}%` : ''}]</span> {s.text}</li>)}
              </ol>
            </div>
          )}
          <JobStatus job={job} error={error} filename="ssml.mp3" />
        </div>
      </div>
    </>
  )
}

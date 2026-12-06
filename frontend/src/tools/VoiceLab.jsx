import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { PageHeader, invalidateVoices, previewVoice } from '../components.jsx'
import { langLabel } from '../util.js'

const KIND = { design: 'Thiết kế', remix: 'Remix', style: 'Remix phong cách' }

// ------------------------------------------------------------ my voices list
function useMyVoices() {
  const [list, setList] = useState([])
  const load = () => api.myVoices().then(setList).catch(() => {})
  useEffect(() => {
    load()
    window.addEventListener('voices-changed', load)
    return () => window.removeEventListener('voices-changed', load)
  }, [])
  return list
}

function MyVoices() {
  const list = useMyVoices()
  const [err, setErr] = useState('')
  const [tryText, setTryText] = useState('')
  const [busy, setBusy] = useState('')

  async function rename(v) {
    const name = prompt('Tên mới', v.name)
    if (!name || name === v.name) return
    await api.renameVoice(v.id, name)
    invalidateVoices()
  }
  async function del(v) {
    if (!confirm(`Xoá giọng "${v.name}"? ${v.kind !== 'style' ? 'Giọng cũng bị xoá khỏi tài khoản Gemini và không khôi phục được.' : ''}`)) return
    setErr('')
    try { await api.deleteVoice(v.id); invalidateVoices() } catch (e) { setErr(e.message) }
  }
  async function tryVoice(v) {
    if (!tryText.trim()) return
    setErr('')
    setBusy(v.id)
    try {
      await previewVoice({ lang: (v.lang || 'vi').split('-')[0], voice_id: v.voice_id, voice_name: v.name, speed: 1, pitch: 0, volume: 100, style: '', model: '' }, tryText)
    } catch (e) { setErr(e.message) } finally { setBusy('') }
  }

  return (
    <div className="card section side">
      <h3>⭐ Giọng của tôi <span className="pill">{list.length}</span></h3>
      <div className="muted small">Giọng ở đây xuất hiện trong mọi ô chọn giọng (TTS, Đa giọng, SRT, Tài liệu, SSML), nhóm “Giọng của tôi”.</div>
      <input className="voice-search" placeholder="Câu để nghe thử, rồi bấm ▶ ở giọng bất kỳ" value={tryText} onChange={(e) => setTryText(e.target.value)} />
      {err && <div className="error small">{err}</div>}
      {!list.length && <div className="empty">Chưa có giọng nào</div>}
      <div className="my-voices">
        {list.map((v) => (
          <div key={v.id} className="my-voice">
            <div className="row">
              <b style={{ flex: 1 }}>{v.name}</b>
              <span className={'tag ' + (v.kind === 'style' ? '' : 'gemini')}>{KIND[v.kind] || v.kind}</span>
            </div>
            <div className="muted small">
              {v.lang ? langLabel(v.lang.split('-')[0]) : 'Đa ngôn ngữ'}
              {v.base_voice ? ` · gốc: ${v.base_voice}` : ''}
              {v.expire ? ` · hết hạn ${v.expire.slice(0, 10)}` : ''}
            </div>
            {v.prompt && <details className="small"><summary className="muted">Mô tả</summary>{v.prompt}</details>}
            <div className="row">
              {v.sample_url ? <audio controls preload="none" src={v.sample_url} style={{ flex: 1, height: 32, minWidth: 0 }} /> : <span className="muted small" style={{ flex: 1 }}>Chưa có bản mẫu</span>}
              <button className="btn tiny" title="Đọc câu thử ở trên" disabled={!tryText.trim() || busy === v.id} onClick={() => tryVoice(v)}>{busy === v.id ? '…' : '▶'}</button>
              <button className="btn tiny" title="Đổi tên" onClick={() => rename(v)}>✎</button>
              <button className="btn tiny danger" title="Xoá" onClick={() => del(v)}>🗑</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function LangSelect({ value, onChange }) {
  const [langs, setLangs] = useState([])
  useEffect(() => { api.languages().then(setLangs).catch(() => {}) }, [])
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      {langs.map((l) => <option key={l.code} value={l.code}>{langLabel(l.code)}</option>)}
    </select>
  )
}

// ------------------------------------------------------------ Voice Design
const TEMPLATES = [
  ['🎙 Podcast nữ miền Nam', 'female', 'Giọng nữ Việt Nam khoảng 28 tuổi, giọng miền Nam tự nhiên, sáng và ấm, thân thiện như đang trò chuyện với bạn bè. Tốc độ vừa phải, ngắt nghỉ tự nhiên, biết nhấn những ý quan trọng. Không đọc cứng nhắc như máy. Chỉ nói tiếng Việt.'],
  ['🎬 Thuyết minh nam miền Bắc', 'male', 'Giọng nam Việt Nam khoảng 40 tuổi, giọng miền Bắc chuẩn, trầm, dày và vững vàng, phong thái thuyết minh phim tài liệu. Nhịp đọc chậm rãi, có kiểm soát, tạo cảm giác tin cậy và lôi cuốn. Phát âm rõ dấu thanh. Chỉ nói tiếng Việt.'],
  ['📚 Kể chuyện ấm áp', 'female', 'Giọng nữ Việt Nam khoảng 35 tuổi, mềm mại, ấm áp, truyền cảm như người kể chuyện đêm khuya. Đọc chậm, nhẹ nhàng, thay đổi ngữ điệu theo cảm xúc của câu chuyện nhưng không cường điệu. Chỉ nói tiếng Việt.'],
  ['📣 Quảng cáo năng động', 'male', 'Giọng nam Việt Nam khoảng 27 tuổi, giọng miền Nam hiện đại, sáng, đầy năng lượng và hào hứng như YouTuber giới thiệu sản phẩm. Nói hơi nhanh, nhấn mạnh từ khoá, có nụ cười trong giọng nhưng không la hét. Chỉ nói tiếng Việt.'],
  ['🇬🇧 English narrator', 'male', 'A calm, warm male voice in his forties with a neutral American accent. Clear articulation, steady pace, gentle authority, like a nature documentary narrator. Natural pauses between sentences.'],
]

export function DesignPage() {
  const [name, setName] = useState('')
  const [lang, setLang] = useState('vi')
  const [gender, setGender] = useState('')
  const [promptText, setPromptText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [made, setMade] = useState(null)

  async function create() {
    setErr('')
    setMade(null)
    setBusy(true)
    try {
      const v = await api.designVoice({ name: name.trim() || 'Giọng mới', prompt: promptText.trim(), lang, gender })
      setMade(v)
      invalidateVoices()
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  const n = promptText.trim().length
  return (
    <>
      <PageHeader title="Thiết kế giọng" subtitle="Mô tả giọng bạn muốn: độ tuổi, giới tính, vùng miền, âm sắc, tốc độ, cảm xúc. Gemini 3.8 tạo một giọng mới, lưu lại và dùng được ở mọi công cụ." />
      <div className="tool-grid">
        <div className="card section">
          <div className="muted small">Mẫu gợi ý:</div>
          <div className="toolbar">
            {TEMPLATES.map(([label, g, p]) => (
              <button key={label} className="btn tiny" onClick={() => { setPromptText(p); setGender(g); setLang(label.includes('English') ? 'en' : 'vi'); if (!name) setName(label.replace(/^\S+\s/, '')) }}>{label}</button>
            ))}
          </div>
          <div className="form-grid">
            <label>Tên giọng<input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} placeholder="VD: Giọng podcast của tôi" /></label>
            <label>Ngôn ngữ<LangSelect value={lang} onChange={setLang} /></label>
            <label>Giới tính
              <select value={gender} onChange={(e) => setGender(e.target.value)}>
                <option value="">Không chỉ định</option><option value="female">Nữ</option><option value="male">Nam</option>
              </select>
            </label>
          </div>
          <label className="col">Mô tả giọng <span className={'muted small' + (n && (n < 20 || n > 1500) ? ' warn' : '')}>{n}/1500 ký tự (tối thiểu 20)</span>
            <textarea className="design-prompt" value={promptText} maxLength={1500} onChange={(e) => setPromptText(e.target.value)}
              placeholder="VD: Giọng nữ Việt Nam khoảng 30 tuổi, giọng miền Nam, ấm áp, rõ ràng, tốc độ vừa phải, như người dẫn podcast. Chỉ nói tiếng Việt." />
          </label>
          <details className="ssml-help">
            <summary>Mẹo viết mô tả</summary>
            <ul className="small">
              <li>Nêu rõ: tuổi, giới tính, vùng miền / accent, âm sắc (trầm, sáng, khàn…), tốc độ, cảm xúc, mục đích sử dụng.</li>
              <li>Ghi “Chỉ nói tiếng Việt” để giọng không lẫn accent khác. Có thể nói rõ điều cần tránh.</li>
              <li>Google sẽ từ chối mô tả giọng trẻ em, giọng bắt chước người thật / người nổi tiếng.</li>
              <li>Bản miễn phí: tối đa 200 giọng lưu, giọng hết hạn sau 1 năm không dùng.</li>
            </ul>
          </details>
          {err && <div className="error">{err}</div>}
          <div className="actions">
            <button className="btn primary" disabled={busy || n < 20 || n > 1500} onClick={create}>{busy ? 'Đang tạo giọng (10–60 giây)…' : '✨ Tạo giọng'}</button>
          </div>
          {made && (
            <div className="job done">
              <div><b>✅ Đã tạo “{made.name}”</b> <span className="muted small">— đã lưu vào Giọng của tôi</span></div>
              {made.sample_url && <audio controls autoPlay src={made.sample_url} />}
            </div>
          )}
        </div>
        <MyVoices />
      </div>
    </>
  )
}

// ------------------------------------------------------------ Voice Remix
const CHANGES = [
  ['Trầm hơn', 'Trầm hơn và ấm hơn một chút, giữ nguyên chất giọng và vùng miền.'],
  ['Chậm hơn', 'Đọc chậm rãi hơn, phát âm rõ ràng, ngắt nghỉ bình tĩnh giữa các câu.'],
  ['Già dặn hơn', 'Lớn hơn khoảng 5–10 tuổi, trầm hơn, chắc chắn và tự tin.'],
  ['Tươi sáng hơn', 'Sáng hơn, nhiều năng lượng hơn, hơi nhanh hơn, có nụ cười trong giọng.'],
  ['Rõ chữ hơn', 'Phụ âm rõ hơn, bình tĩnh, không vội, dễ nghe qua điện thoại.'],
  ['Thì thầm', 'Nói nhỏ nhẹ, gần như thì thầm, thân mật như kể bí mật.'],
]

export function RemixPage() {
  const [lang, setLang] = useState('vi')
  const [voices, setVoices] = useState([])
  const [base, setBase] = useState('gemini:Kore')
  const [change, setChange] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [previewing, setPreviewing] = useState(false)
  const [err, setErr] = useState('')
  const [res, setRes] = useState(null)

  useEffect(() => {
    const load = () => api.voices(lang).then((vs) => setVoices(vs.filter((v) => v.provider === 'gemini'))).catch(() => {})
    load()
    window.addEventListener('voices-changed', load)
    return () => window.removeEventListener('voices-changed', load)
  }, [lang])

  const groups = [
    ['⭐ Giọng của tôi', voices.filter((v) => v.mine)],
    ['Gemini · Giọng Việt có phong cách', voices.filter((v) => v.id.startsWith('gemini-vi:'))],
    ['Gemini · Đa ngôn ngữ', voices.filter((v) => v.id.startsWith('gemini:'))],
  ].filter(([, items]) => items.length)

  async function preview() {
    setErr('')
    setPreviewing(true)
    try { await previewVoice({ lang, voice_id: base, voice_name: '', speed: 1, pitch: 0, volume: 100, style: '', model: '' }) }
    catch (e) { setErr(e.message) } finally { setPreviewing(false) }
  }

  async function create() {
    setErr('')
    setRes(null)
    setBusy(true)
    const baseName = voices.find((v) => v.id === base)?.name || base
    try {
      const r = await api.remixVoice({ name: name.trim() || `${baseName.split(' ')[0]} remix`, base_voice_id: base, change: change.trim(), lang })
      setRes(r)
      invalidateVoices()
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <>
      <PageHeader title="Remix giọng" subtitle="Chọn một giọng Gemini gần với ý bạn, rồi mô tả điều muốn đổi: trầm hơn, ấm hơn, chậm hơn… Giọng mới được lưu lại, giọng gốc giữ nguyên." />
      <div className="tool-grid">
        <div className="card section">
          <h3><span className="step">1</span> Chọn giọng gốc</h3>
          <div className="row">
            <div style={{ width: 170 }}><LangSelect value={lang} onChange={setLang} /></div>
            <select style={{ flex: 1 }} value={base} onChange={(e) => setBase(e.target.value)}>
              {groups.map(([g, items]) => (
                <optgroup key={g} label={g}>{items.map((v) => <option key={v.id} value={v.id}>{v.name} — {v.description}</option>)}</optgroup>
              ))}
            </select>
            <button className="btn tiny" disabled={previewing} onClick={preview}>{previewing ? '…' : '▶ Nghe'}</button>
          </div>

          <h3><span className="step">2</span> Mô tả thay đổi</h3>
          <div className="toolbar">
            {CHANGES.map(([l, t]) => <button key={l} className="btn tiny" onClick={() => setChange(t)}>{l}</button>)}
          </div>
          <textarea className="design-prompt small-prompt" maxLength={1000} value={change} onChange={(e) => setChange(e.target.value)}
            placeholder="VD: Trầm và ấm hơn một chút, giữ nguyên giọng vùng miền." />
          <div className="muted small">Mỗi lần đổi một hai đặc điểm thì giữ được chất giọng tốt hơn.</div>

          <h3><span className="step">3</span> Đặt tên và tạo</h3>
          <input className="voice-search" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} placeholder="Tên giọng mới" />
          {err && <div className="error">{err}</div>}
          <div className="actions">
            <button className="btn primary" disabled={busy || change.trim().length < 5} onClick={create}>{busy ? 'Đang remix…' : '🔀 Remix giọng'}</button>
          </div>
          {res && (
            <div className="job done">
              <div><b>✅ Đã tạo “{res.voice.name}”</b> <span className="tag">{res.mode === 'api' ? 'Remix Gemini' : 'Remix phong cách'}</span></div>
              {res.note && <div className="muted small">{res.note}</div>}
              {res.voice.sample_url && <audio controls autoPlay src={res.voice.sample_url} />}
            </div>
          )}
          <div className="hint">
            Remix thật của Gemini (tạo giọng mới từ giọng gốc) cần tài khoản Google AI <b>Paid Tier 1</b>. Với tài khoản miễn phí, app tạo
            <b> remix phong cách</b>: giữ nguyên giọng gốc và luôn gửi kèm mô tả thay đổi mỗi lần đọc.
          </div>
        </div>
        <MyVoices />
      </div>
    </>
  )
}

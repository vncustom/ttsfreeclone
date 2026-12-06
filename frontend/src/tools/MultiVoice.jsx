import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { DEFAULT_VOICE, JobStatus, PageHeader, VoicePicker, previewVoice, useJob, voiceCfg } from '../components.jsx'
import { estimateSeconds, fmtTime, loadJSON, saveJSON } from '../util.js'

const NAM = { ...DEFAULT_VOICE, voice_id: 'edge:vi-VN-NamMinhNeural', voice_name: 'NamMinh (Natural)' }
const SAMPLE_SPEAKERS = [{ name: 'Lan', voice: DEFAULT_VOICE }, { name: 'Minh', voice: NAM }]
let uid = 1
const block = (speaker, text) => ({ id: uid++, speaker, text })
const SAMPLE_BLOCKS = [
  block('Lan', 'Chào Minh, cuối tuần này bạn có kế hoạch gì chưa?'),
  block('Minh', 'Mình định đi leo núi với mấy người bạn. Lan đi cùng không?'),
  block('Lan', 'Nghe hay đấy! Mấy giờ xuất phát vậy?'),
  block('Minh', 'Sáu giờ sáng thứ Bảy nhé.'),
]

/** "Tên: nội dung" per line → blocks. Lines without a name continue the previous block. */
export function parseScript(src) {
  const out = []
  for (const raw of src.split(/\r?\n/)) {
    const line = raw.trim()
    if (!line) continue
    const m = line.match(/^\[?([^:\]\n]{1,30})\]?\s*[:：]\s*(.+)$/)
    if (m) out.push({ speaker: m[1].trim(), text: m[2].trim() })
    else if (out.length) out[out.length - 1].text += ' ' + line
    else out.push({ speaker: '', text: line })
  }
  return out
}

export default function MultiVoicePage() {
  const [speakers, setSpeakers] = useState(() => loadJSON('mv:speakers', SAMPLE_SPEAKERS))
  const [blocks, setBlocks] = useState(() => {
    const b = loadJSON('mv:blocks', null)
    return b ? b.map((x) => ({ ...x, id: uid++ })) : SAMPLE_BLOCKS
  })
  const [gap, setGap] = useState(350)
  const [importOpen, setImportOpen] = useState(false)
  const [script, setScript] = useState('')
  const [previewing, setPreviewing] = useState(null)
  const [err, setErr] = useState('')
  const { job, error, busy, start } = useJob()

  useEffect(() => saveJSON('mv:speakers', speakers), [speakers])
  useEffect(() => saveJSON('mv:blocks', blocks.map(({ speaker, text }) => ({ speaker, text }))), [blocks])

  const names = speakers.map((s) => s.name)
  const chars = blocks.reduce((n, b) => n + b.text.length, 0)

  function setSpeaker(i, patch) { setSpeakers(speakers.map((s, j) => (j === i ? { ...s, ...patch } : s))) }
  function renameSpeaker(i, name) {
    const old = speakers[i].name
    setSpeaker(i, { name })
    setBlocks(blocks.map((b) => (b.speaker === old ? { ...b, speaker: name } : b)))
  }
  function addSpeaker(name) {
    let n = name || `Người ${speakers.length + 1}`
    while (names.includes(n)) n += '*'
    const voice = speakers.length % 2 ? DEFAULT_VOICE : NAM
    setSpeakers((s) => [...s, { name: n, voice }])
    return n
  }
  function removeSpeaker(i) {
    if (speakers.length <= 1) return
    const fallback = speakers[i === 0 ? 1 : 0].name
    setBlocks(blocks.map((b) => (b.speaker === speakers[i].name ? { ...b, speaker: fallback } : b)))
    setSpeakers(speakers.filter((_, j) => j !== i))
  }
  const setBlock = (id, patch) => setBlocks(blocks.map((b) => (b.id === id ? { ...b, ...patch } : b)))
  function move(i, d) {
    const j = i + d
    if (j < 0 || j >= blocks.length) return
    const nb = [...blocks]
    ;[nb[i], nb[j]] = [nb[j], nb[i]]
    setBlocks(nb)
  }

  function doImport() {
    const parsed = parseScript(script)
    if (!parsed.length) return
    const known = new Set(names)
    const newSpk = []
    for (const p of parsed) {
      if (!p.speaker) p.speaker = names[0]
      if (!known.has(p.speaker)) { known.add(p.speaker); newSpk.push(p.speaker) }
    }
    setSpeakers([...speakers, ...newSpk.map((n, k) => ({ name: n, voice: (speakers.length + k) % 2 ? NAM : DEFAULT_VOICE }))])
    setBlocks(parsed.map((p) => block(p.speaker, p.text)))
    setImportOpen(false)
  }

  async function previewBlock(b) {
    const s = speakers.find((x) => x.name === b.speaker)
    if (!s || !b.text.trim()) return
    setErr('')
    setPreviewing(b.id)
    try { await previewVoice(s.voice, b.text) } catch (e) { setErr(e.message) } finally { setPreviewing(null) }
  }

  function generate() {
    setErr('')
    const sp = Object.fromEntries(speakers.map((s) => [s.name, voiceCfg(s.voice)]))
    start(api.multi({ speakers: sp, blocks: blocks.map(({ speaker, text }) => ({ speaker, text })), gap_ms: gap }))
  }

  return (
    <>
      <PageHeader title="TTS Đa giọng đọc" subtitle="Gán nhiều giọng đọc khác nhau trong cùng một kịch bản. Phù hợp cho podcast, kể chuyện và video hội thoại." />

      <div className="card section">
        <div className="section-head">
          <h3>Thư viện giọng nói <span className="pill">{speakers.length}</span></h3>
          <button className="btn primary tiny" onClick={() => addSpeaker()}>+ Thêm giọng</button>
        </div>
        <div className="speakers">
          {speakers.map((s, i) => (
            <div key={i} className="speaker">
              <input className="speaker-name" value={s.name} onChange={(e) => renameSpeaker(i, e.target.value)} />
              <VoicePicker compact value={s.voice} onChange={(v) => setSpeaker(i, { voice: v })} />
              <button className="btn tiny danger" title="Xoá giọng" onClick={() => removeSpeaker(i)} disabled={speakers.length <= 1}>🗑</button>
            </div>
          ))}
        </div>
      </div>

      <div className="card section">
        <button className="link-btn" onClick={() => setImportOpen(!importOpen)}>⚡ Nhập nhanh kịch bản {importOpen ? '▴' : '▾'}</button>
        {importOpen && (
          <div className="import">
            <textarea rows={7} value={script} onChange={(e) => setScript(e.target.value)}
              placeholder={'Mỗi dòng một câu theo dạng  Tên: nội dung\nLan: Chào bạn!\nMinh: Chào Lan, khoẻ không?'} />
            <div className="row">
              <span className="muted small">Tên mới sẽ tự được thêm vào thư viện giọng. Kịch bản hiện tại sẽ bị thay thế.</span>
              <button className="btn primary tiny" style={{ marginLeft: 'auto' }} onClick={doImport}>Nhập</button>
            </div>
          </div>
        )}

        <div className="section-head" style={{ marginTop: 12 }}>
          <h3>Soạn thảo kịch bản</h3>
          <span className="muted small">{blocks.length} block · {chars.toLocaleString('vi-VN')} ký tự · ~{fmtTime(estimateSeconds(chars))}</span>
        </div>

        <div className="blocks">
          {blocks.map((b, i) => (
            <div key={b.id} className="block">
              <div className="block-side">
                <span className="block-num">{i + 1}</span>
                <select value={b.speaker} onChange={(e) => setBlock(b.id, { speaker: e.target.value })}>
                  {names.map((n) => <option key={n}>{n}</option>)}
                </select>
              </div>
              <textarea rows={2} value={b.text} onChange={(e) => setBlock(b.id, { text: e.target.value })} />
              <div className="block-actions">
                <button className="btn tiny" onClick={() => previewBlock(b)} disabled={previewing === b.id}>{previewing === b.id ? '…' : '▶'}</button>
                <button className="btn tiny" onClick={() => move(i, -1)} title="Lên">↑</button>
                <button className="btn tiny" onClick={() => move(i, 1)} title="Xuống">↓</button>
                <button className="btn tiny danger" onClick={() => setBlocks(blocks.filter((x) => x.id !== b.id))} title="Xoá">✕</button>
              </div>
            </div>
          ))}
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn tiny" onClick={() => setBlocks([...blocks, block(blocks.at(-1)?.speaker === names[0] ? names[1] || names[0] : names[0], '')])}>+ Thêm block</button>
          <button className="btn tiny ghost" onClick={() => confirm('Xoá toàn bộ kịch bản?') && setBlocks([block(names[0], '')])}>Xoá toàn bộ</button>
          <label className="row small" style={{ marginLeft: 'auto' }}>Nghỉ giữa câu
            <input type="number" min="0" max="5000" step="50" value={gap} onChange={(e) => setGap(+e.target.value)} style={{ width: 70 }} /> ms
          </label>
        </div>
        {err && <div className="error">{err}</div>}
        <div className="actions">
          <button className="btn primary" disabled={busy || !chars} onClick={generate}>{busy ? 'Đang tạo…' : '✨ Chuyển thành giọng nói'}</button>
        </div>
        <JobStatus job={job} error={error} filename="hoi-thoai.mp3" />
      </div>
    </>
  )
}

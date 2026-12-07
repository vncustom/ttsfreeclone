import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api.js'
import { PREVIEW_TEXT, groupOf, langLabel, modelLabel } from './util.js'
import MultiVoicePage from './tools/MultiVoice.jsx'
import DocumentPage from './tools/Document.jsx'
import SrtPage from './tools/Srt.jsx'
import SsmlPage from './tools/Ssml.jsx'
import { DesignPage, RemixPage } from './tools/VoiceLab.jsx'
import { TranslateSrtPage, VideoSrtPage } from './tools/Subtitles.jsx'
import SlideshowPage from './tools/Slideshow.jsx'
import DubbingPage from './tools/Dubbing.jsx'
import FilesPage from './tools/Files.jsx'

const SAMPLE = 'Xin chào! Đây là giọng đọc AI chạy trên máy của bạn. Hãy thay câu này bằng văn bản của bạn.'

const PAGES = { multi: MultiVoicePage, doc: DocumentPage, srt: SrtPage, ssml: SsmlPage, design: DesignPage, remix: RemixPage, v2srt: VideoSrtPage, srttr: TranslateSrtPage, slides: SlideshowPage, dubbing: DubbingPage, files: FilesPage }

const MENU = [
  { group: 'Chuyển văn bản', icon: '🔊', items: [
    { key: 'tts', label: 'Chuyển văn bản (TTS)' },
    { key: 'multi', label: 'TTS Đa giọng đọc' },
    { key: 'design', label: 'Thiết kế giọng' },
    { key: 'remix', label: 'Remix giọng' },
    { key: 'doc', label: 'Tài liệu → Giọng nói' },
    { key: 'ssml', label: 'TTS Forge SSML' },
  ] },
  { group: 'Sáng tạo Video', icon: '🎬', items: [
    { key: 'dubbing', label: 'Lồng tiếng' },
    { key: 'slides', label: 'Ảnh → Video' },
    { key: 'srt', label: 'SRT → Giọng nói' },
    { key: 'v2srt', label: 'Video → SRT' },
    { key: 'srttr', label: 'Dịch SRT' },
  ] },
  { group: 'Tài nguyên', icon: '📁', items: [
    { key: 'files', label: 'Quản lý file' },
  ] },
]

const PROVIDERS = [
  { key: 'all', label: 'Tất cả' },
  { key: 'azure', label: 'AZURE' },
  { key: 'gemini', label: 'GEMINI' },
  { key: 'google', label: 'GOOGLE' },
  { key: 'openai', label: 'OPENAI' },
]

function greeting() {
  const h = new Date().getHours()
  return h < 11 ? 'Chào buổi sáng' : h < 14 ? 'Chào buổi trưa' : h < 18 ? 'Chào buổi chiều' : 'Chào buổi tối'
}

export default function App() {
  const [page, setPageState] = useState(() => location.hash.slice(1) || 'tts')
  const setPage = (p) => { setPageState(p); history.replaceState(null, '', '#' + p) }
  useEffect(() => {
    const on = () => { setPageState(location.hash.slice(1) || 'tts'); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  const [dark, setDark] = useState(() => localStorage.getItem('dark') === '1')
  const [collapsed, setCollapsed] = useState({})
  const [search, setSearch] = useState('')

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    localStorage.setItem('dark', dark ? '1' : '0')
  }, [dark])

  const current = MENU.flatMap((g) => g.items).find((i) => i.key === page)

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand"><span className="logo">🎙️</span> TTS Local</div>
        <input className="tool-search" placeholder="Tìm công cụ…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <nav>
          {MENU.map((g) => {
            const items = g.items.filter((i) => i.label.toLowerCase().includes(search.toLowerCase()))
            if (!items.length) return null
            return (
              <div key={g.group} className="nav-group">
                <button className="nav-head" onClick={() => setCollapsed({ ...collapsed, [g.group]: !collapsed[g.group] })}>
                  <span>{g.icon}</span><span className="nav-head-label">{g.group}</span>
                  <span className="chev">{collapsed[g.group] ? '›' : '⌄'}</span>
                </button>
                {!collapsed[g.group] && items.map((i) => (
                  <button key={i.key} className={'nav-item' + (page === i.key ? ' active' : '')} onClick={() => setPage(i.key)}>
                    {i.label}{i.soon && <span className="badge-soon">SOON</span>}
                  </button>
                ))}
              </div>
            )
          })}
        </nav>
        <div className="sidebar-foot">
          <button className="icon-btn" title="Chế độ tối" onClick={() => setDark(!dark)}>{dark ? '☀️' : '🌙'}</button>
          <span className="muted small">Chạy local · không giới hạn</span>
        </div>
      </aside>

      <div className="main-col">
        <header className="topbar">
          <div>
            <div className="greet-small">{greeting().toUpperCase()}</div>
            <div className="greet">Xin chào, bạn 👋</div>
          </div>
        </header>
        <main className="content">
          {page === 'tts' ? <TTSPage /> : PAGES[page] ? (() => { const P = PAGES[page]; return <P key={page} /> })() : (
            <div className="soon-page">
              <h1>{current?.label}</h1>
              <p>Công cụ này sẽ được làm ở giai đoạn sau (xem PLAN.md).</p>
            </div>
          )}
        </main>
      </div>
    </div>
  )
}

function TTSPage() {
  const [text, setText] = useState(SAMPLE)
  const [mode, setMode] = useState('single')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [voice, setVoice] = useState(null)
  const [settings, setSettings] = useState({ speed: 1, pitch: 0, volume: 100, style: '', model: localStorage.getItem('gemini_model') || '' })
  const [historyKey, setHistoryKey] = useState(0)
  const previewAudio = useRef(null)

  async function generate(preview = false, overrideVoice = null, overrideText = null, sample = false) {
    const v = overrideVoice || voice
    if (!v) return setError('Hãy chọn một giọng đọc')
    const t = overrideText ?? text
    if (!t.trim()) return setError('Hãy nhập văn bản')
    setError('')
    setBusy(true)
    try {
      const res = await api.tts({
        text: t, voice_id: v.id, voice_name: v.name, ...settings,
        mode: preview ? 'single' : mode, preview, sample,
      })
      if (preview) {
        previewAudio.current?.pause()
        previewAudio.current = new Audio(res.items[0].url)
        previewAudio.current.play()
      } else {
        setResult(res)
        setHistoryKey((k) => k + 1)
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="hero">
        <h1>Chuyển Văn Bản Thành Giọng Nói</h1>
        <p>Tạo giọng đọc tự nhiên trong vài giây, ngay trên máy của bạn. Phù hợp cho <b>lồng tiếng video, bài giảng, audiobook, TikTok/Reels</b>.</p>
      </section>

      <div className="tts-grid">
        <div className="editor card">
          <div className="seg">
            <button className={mode === 'single' ? 'on' : ''} onClick={() => setMode('single')}>📄 Văn bản đơn</button>
            <button className={mode === 'paragraphs' ? 'on' : ''} onClick={() => setMode('paragraphs')} title="Mỗi đoạn ra 1 file audio riêng">☰ Nhiều đoạn</button>
          </div>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !busy) { e.preventDefault(); generate(false) } }}
            title="Ctrl + Enter để tạo audio"
            placeholder="Nhập hoặc dán văn bản của bạn vào đây, sau đó nhấn Tạo audio 👇"
          />
          <div className="editor-foot">
            <span className="muted">{text.length.toLocaleString('vi-VN')} kí tự{mode === 'paragraphs' && ` · ${text.split(/\n/).filter((s) => s.trim()).length} đoạn`}</span>
            <button className="btn ghost" onClick={() => { setText(''); setResult(null) }}>Xoá</button>
          </div>
          {error && <div className="error">{error}</div>}
          {result && <ResultList result={result} />}
        </div>

        <VoicePanel
          text={text}
          voice={voice} setVoice={setVoice}
          settings={settings} setSettings={setSettings}
          busy={busy}
          onPreviewVoice={(v, lang) => generate(true, v, PREVIEW_TEXT[lang] || PREVIEW_TEXT.en, true)}
          onPreview={() => generate(true, null, text.slice(0, 200))}
          onGenerate={() => generate(false)}
          historyKey={historyKey}
        />
      </div>
    </>
  )
}

function ResultList({ result }) {
  const multi = result.items.length > 1
  return (
    <div className="results">
      <div className="results-head row">
        <span style={{ flex: 1 }}>Kết quả ({result.items.length} file)</span>
        {multi && <>
          <a className="btn tiny" href={api.zipUrl(result.batch)}>⬇ Tải tất cả (ZIP)</a>
          <a className="btn tiny" href={api.mergedUrl(result.batch)}>⬇ Ghép thành 1 file</a>
        </>}
      </div>
      {result.items.map((it) => (
        <div key={it.url} className="result-item">
          {result.items.length > 1 && <div className="muted small">Đoạn {it.index}: {it.text.slice(0, 80)}{it.text.length > 80 && '…'}</div>}
          <div className="row">
            <audio controls src={it.url} autoPlay={result.items.length === 1} />
            <a className="btn" href={it.url} download>⬇ Tải về</a>
          </div>
        </div>
      ))}
    </div>
  )
}

function VoicePanel({ text, voice, setVoice, settings, setSettings, busy, onPreviewVoice, onPreview, onGenerate, historyKey }) {
  const [tab, setTab] = useState('voices')
  const [langs, setLangs] = useState([])
  const [lang, setLang] = useState(() => localStorage.getItem('lang') || 'vi')
  const [voices, setVoices] = useState([])
  const [provider, setProvider] = useState('all')
  const [listTab, setListTab] = useState('all')
  const [q, setQ] = useState('')
  const [showCfg, setShowCfg] = useState(false)
  const [geminiOn, setGeminiOn] = useState(false)
  const [models, setModels] = useState([])
  const [status, setStatus] = useState(null)

  useEffect(() => {
    api.languages().then(setLangs).catch(() => {})
    api.status().then((s) => {
      setStatus(s)
      setGeminiOn(s.gemini)
      setModels(s.gemini_models || [])
      setSettings((st) => ({ ...st, model: st.model || s.gemini_default_model }))
    }).catch(() => {})
  }, [historyKey])

  const providers = PROVIDERS.filter((p) => p.key === 'all' || p.key === 'azure' || status?.[p.key])

  useEffect(() => {
    localStorage.setItem('lang', lang)
    api.voices(lang).then((vs) => {
      setVoices(vs)
      const saved = localStorage.getItem('voice:' + lang)
      setVoice(vs.find((v) => v.id === saved) || vs.find((v) => v.lang !== '*') || vs[0] || null)
    }).catch(() => setVoices([]))
  }, [lang])

  // refresh "recent" ranks after each generation, keep the current selection
  useEffect(() => {
    if (historyKey) api.voices(lang).then(setVoices).catch(() => {})
  }, [historyKey])
  useEffect(() => {
    const on = () => api.voices(lang).then(setVoices).catch(() => {})
    window.addEventListener('voices-changed', on)
    return () => window.removeEventListener('voices-changed', on)
  }, [lang])

  const [detectMsg, setDetectMsg] = useState('')
  async function detectLang() {
    setDetectMsg('')
    try {
      const { lang: code } = await api.detectLanguage(text)
      setLang(code)
      setDetectMsg(`Đã nhận diện: ${langLabel(code)}`)
    } catch (e) {
      setDetectMsg(e.message)
    }
  }

  const filtered = useMemo(() => {
    const out = voices.filter((v) =>
      (provider === 'all' || v.provider === provider) &&
      (listTab === 'all' || (listTab === 'fav' && v.favorite) || (listTab === 'recent' && v.recent != null) || (listTab === 'mine' && v.mine)) &&
      (v.name + ' ' + v.description + ' ' + v.locale).toLowerCase().includes(q.toLowerCase()))
    if (listTab === 'recent') out.sort((a, b) => a.recent - b.recent)
    return out
  }, [voices, provider, listTab, q])

  function pick(v) {
    setVoice(v)
    localStorage.setItem('voice:' + lang, v.id)
  }

  async function toggleFav(v, e) {
    e.stopPropagation()
    await api.setFavorite(v.id, !v.favorite)
    setVoices(voices.map((x) => (x.id === v.id ? { ...x, favorite: !x.favorite } : x)))
  }

  const isGemini = voice?.provider === 'gemini'

  return (
    <section className="voice-panel card">
      <div className="tabs">
        <button className={tab === 'voices' ? 'on' : ''} onClick={() => setTab('voices')}>Giọng đọc</button>
        <button className={tab === 'history' ? 'on' : ''} onClick={() => setTab('history')}>Lịch sử</button>
      </div>

      {tab === 'voices' ? (
        <>
          <div className="row">
            <select className="lang-select" value={lang} onChange={(e) => { setLang(e.target.value); setDetectMsg('') }}>
              {langs.map((l) => <option key={l.code} value={l.code}>{langLabel(l.code)} ({l.voices})</option>)}
            </select>
            <button className="btn detect" onClick={detectLang} title="Tự nhận diện ngôn ngữ từ văn bản">⚡ Nhận diện</button>
          </div>
          {detectMsg && <div className="hint">{detectMsg}</div>}

          <div className="subtabs">
            <button className={listTab === 'all' ? 'on' : ''} onClick={() => setListTab('all')}>Tất cả</button>
            <button className={listTab === 'recent' ? 'on' : ''} onClick={() => setListTab('recent')}>🕘 Gần đây</button>
            <button className={listTab === 'fav' ? 'on' : ''} onClick={() => setListTab('fav')}>★ Yêu thích</button>
            <button className={listTab === 'mine' ? 'on' : ''} onClick={() => setListTab('mine')}>⭐ Của tôi</button>
          </div>
          <div className="chips">
            {providers.map((p) => (
              <button key={p.key} className={provider === p.key ? 'on' : ''} onClick={() => setProvider(p.key)}>{p.label}</button>
            ))}
          </div>
          {!geminiOn && <div className="hint">Thêm <code>GEMINI_API_KEY</code> vào <code>backend/.env</code> để dùng 30 giọng Gemini.</div>}
          <div className="row">
            <input className="voice-search" placeholder="Chọn giọng đọc" value={q} onChange={(e) => setQ(e.target.value)} />
            <span className="muted small">{filtered.length}/{voices.length}</span>
          </div>

          <div className="voice-list">
            {filtered.map((v, i) => (
              <div key={v.id} style={{ display: 'contents' }}>
              {listTab !== 'recent' && groupOf(v) !== groupOf(filtered[i - 1]) && <div className="voice-group">{groupOf(v)}</div>}
              <div className={'voice' + (voice?.id === v.id ? ' sel' : '')} onClick={() => pick(v)}>
                <div className="voice-top">
                  <span className="voice-name">{v.name}</span>
                  <button className="star" onClick={(e) => toggleFav(v, e)} title="Yêu thích">{v.favorite ? '★' : '☆'}</button>
                </div>
                <div className="voice-meta">
                  <span className={'tag ' + v.provider}>{v.provider.toUpperCase()}</span>
                  <span className="stars">{'★'.repeat(v.stars)}{'☆'.repeat(5 - v.stars)}</span>
                  <span className="muted small">{v.locale !== '*' ? v.locale + ' · ' : ''}{v.description}</span>
                </div>
                <button className="btn tiny" disabled={busy} onClick={(e) => { e.stopPropagation(); onPreviewVoice(v, lang) }}>▶ Nghe thử</button>
              </div>
              </div>
            ))}
            {!filtered.length && <div className="empty">Không có giọng phù hợp</div>}
          </div>

          <div className="cfg-toggle">
            <button className="btn ghost" onClick={() => setShowCfg(!showCfg)}>⚙ Cài đặt {showCfg ? '▴' : '▾'}</button>
          </div>
          {showCfg && (
            <div className="cfg">
              <label>Tốc độ <b>{settings.speed.toFixed(1)}x</b>
                <input type="range" min="0.5" max="2" step="0.1" value={settings.speed} onChange={(e) => setSettings({ ...settings, speed: +e.target.value })} />
              </label>
              {!isGemini && (
                <label>Cao độ <b>{settings.pitch} Hz</b>
                  <input type="range" min="-50" max="50" step="1" value={settings.pitch} onChange={(e) => setSettings({ ...settings, pitch: +e.target.value })} />
                </label>
              )}
              <label>Âm lượng <b>{settings.volume}%</b>
                <input type="range" min="0" max="200" step="5" value={settings.volume} onChange={(e) => setSettings({ ...settings, volume: +e.target.value })} />
              </label>
            </div>
          )}
          {isGemini && (
            <div className="cfg gemini-cfg">
              <label>Model Gemini
                <select value={settings.model} onChange={(e) => { localStorage.setItem('gemini_model', e.target.value); setSettings({ ...settings, model: e.target.value }) }}>
                  {models.map((m) => <option key={m.id} value={m.id}>{modelLabel(m, status)}</option>)}
                </select>
              </label>
              <label>Phong cách đọc (tuỳ chọn)
                <input type="text" placeholder="VD: Đọc ấm áp, chậm rãi như kể chuyện" value={settings.style} onChange={(e) => setSettings({ ...settings, style: e.target.value })} />
              </label>
              <div className="muted small">Văn bản dài được tự chia nhỏ rồi ghép lại. Âm lượng ở phần Cài đặt cũng áp dụng cho Gemini.</div>
            </div>
          )}

          <div className="actions">
            <button className="btn" disabled={busy} onClick={onPreview}>▶ Nghe thử</button>
            <button className="btn primary" disabled={busy} onClick={onGenerate}>{busy ? 'Đang tạo…' : '✨ Tạo audio'}</button>
          </div>
        </>
      ) : (
        <HistoryTab refreshKey={historyKey} />
      )}
    </section>
  )
}

function HistoryTab({ refreshKey }) {
  const [period, setPeriod] = useState('last7days')
  const [pageSize, setPageSize] = useState(10)
  const [page, setPage] = useState(1)
  const [data, setData] = useState({ total: 0, items: [] })

  const load = () => api.history(period, page, pageSize).then(setData).catch(() => {})
  useEffect(() => { load() }, [period, page, pageSize, refreshKey])

  async function del(id) {
    if (!confirm('Xoá mục này và file audio của nó?')) return
    await api.deleteHistory(id)
    load()
  }

  const pages = Math.max(1, Math.ceil(data.total / pageSize))
  return (
    <div className="history">
      <div className="row">
        <select value={period} onChange={(e) => { setPeriod(e.target.value); setPage(1) }}>
          <option value="today">Hôm nay</option>
          <option value="yesterday">Hôm qua</option>
          <option value="last7days">7 ngày gần đây</option>
          <option value="last30days">30 ngày gần đây</option>
          <option value="thisMonth">Tháng này</option>
          <option value="all">Tất cả</option>
        </select>
        <select value={pageSize} onChange={(e) => { setPageSize(+e.target.value); setPage(1) }}>
          {[10, 20, 50, 100].map((n) => <option key={n}>{n}</option>)}
        </select>
      </div>
      {!data.items.length && <div className="empty">Dữ liệu trống</div>}
      {data.items.map((h) => (
        <div key={h.id} className="hist-item">
          <div className="hist-top">
            <b>{h.voice_name || h.voice_id}</b>
            <span className="muted small">{h.created.replace('T', ' ')} · {h.chars} kí tự</span>
          </div>
          <div className="hist-text">{h.text.slice(0, 140)}{h.text.length > 140 && '…'}</div>
          <div className="row">
            <audio controls preload="none" src={h.url} />
            <a className="btn tiny" href={h.url} download>⬇</a>
            <button className="btn tiny danger" onClick={() => del(h.id)}>🗑</button>
          </div>
        </div>
      ))}
      {pages > 1 && (
        <div className="pager">
          <button className="btn tiny" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
          <span>{page}/{pages}</span>
          <button className="btn tiny" disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button>
        </div>
      )}
    </div>
  )
}

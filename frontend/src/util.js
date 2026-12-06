const viNames = new Intl.DisplayNames(['vi'], { type: 'language' })
const enNames = new Intl.DisplayNames(['en'], { type: 'language' })

export const langLabel = (c) => { try { return `${viNames.of(c)} - ${enNames.of(c)}` } catch { return c } }

export function groupOf(v) {
  if (!v) return null
  if (v.mine) return '⭐ Giọng của tôi'
  if (v.provider === 'azure') return 'Microsoft Azure Neural · miễn phí'
  if (v.provider === 'google') return 'Google Cloud TTS'
  if (v.provider === 'openai') return 'OpenAI'
  if (v.id.startsWith('gemini-vi:')) return 'Gemini · Giọng Việt có phong cách'
  return 'Gemini · Đa ngôn ngữ'
}

/** "Gemini 3.8 Flash (hết lượt, mở lại sau 5 giờ)" */
export function modelLabel(m, status) {
  const wait = status?.gemini_quota_wait?.[m.id]
  if (!wait) return m.name
  const h = Math.ceil(wait / 3600)
  return `${m.name} (hết lượt hôm nay, ~${h} giờ nữa)`
}

export const PREVIEW_TEXT = {
  vi: 'Xin chào, đây là giọng đọc mẫu.',
  en: 'Hello, this is a sample voice.',
}

export const fmtTime = (s) => {
  s = Math.max(0, s)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60)
  return (h ? `${h}:${String(m).padStart(2, '0')}` : `${m}`) + `:${String(sec).padStart(2, '0')}`
}

// rough speaking rate for estimates
export const estimateSeconds = (chars) => Math.round(chars / 15)

export function loadJSON(key, fallback) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback } catch { return fallback }
}
export const saveJSON = (key, v) => localStorage.setItem(key, JSON.stringify(v))

async function req(url, opts = {}) {
  const r = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.detail ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)) : `HTTP ${r.status}`)
  return data
}

export const api = {
  status: () => req('/api/status'),
  languages: () => req('/api/languages'),
  voices: (lang) => req(`/api/voices?lang=${encodeURIComponent(lang)}`),
  tts: (body) => req('/api/tts', { method: 'POST', body }),
  history: (period, page, pageSize) => req(`/api/history?period=${period}&page=${page}&page_size=${pageSize}`),
  deleteHistory: (id) => req(`/api/history/${id}`, { method: 'DELETE' }),
  detectLanguage: (text) => req('/api/detect-language', { method: 'POST', body: { text } }),
  zipUrl: (batch) => `/api/batch/${batch}/zip`,
  mergedUrl: (batch) => `/api/batch/${batch}/merged`,
  job: (id) => req(`/api/jobs/${id}`),
  multi: (body) => req('/api/multi', { method: 'POST', body }),
  docExtract: async (file) => {
    const fd = new FormData()
    fd.append('file', file)
    const r = await fetch('/api/document/extract', { method: 'POST', body: fd })
    const data = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`)
    return data
  },
  docTts: (body) => req('/api/document/tts', { method: 'POST', body }),
  srtParse: (srt) => req('/api/srt/parse', { method: 'POST', body: { srt } }),
  srtTts: (body) => req('/api/srt/tts', { method: 'POST', body }),
  ssml: (body) => req('/api/ssml', { method: 'POST', body }),
  myVoices: () => req('/api/my-voices'),
  designVoice: (body) => req('/api/voices/design', { method: 'POST', body }),
  remixVoice: (body) => req('/api/voices/remix', { method: 'POST', body }),
  renameVoice: (id, name) => req(`/api/my-voices/${id}`, { method: 'PATCH', body: { name } }),
  deleteVoice: (id) => req(`/api/my-voices/${id}`, { method: 'DELETE' }),
  setFavorite: (voice_id, favorite) => req('/api/favorites', { method: 'POST', body: { voice_id, favorite } }),
}

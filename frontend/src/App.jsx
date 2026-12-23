import { useEffect, useMemo, useRef, useState } from 'react'
import { createClient } from '@supabase/supabase-js'
import { Analytics } from '@vercel/analytics/react'
import {
  ArrowRight,
  BookOpenText,
  Check,
  ChevronDown,
  Eraser,
  FileText,
  Layers3,
  Link2,
  LoaderCircle,
  Lock,
  LogOut,
  Mail,
  Menu,
  MessageSquare,
  Moon,
  Plus,
  Search,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react'
import { splitCitationParts } from './citations.js'
import {
  clearChatHistory,
  createChat,
  groupCitations,
  removeChat,
  resolveScopeDocs,
  toggleTypeGroup,
  TYPE_GROUPS,
} from './chats.js'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const supabase =
  import.meta.env.VITE_SUPABASE_URL && import.meta.env.VITE_SUPABASE_ANON_KEY
    ? createClient(import.meta.env.VITE_SUPABASE_URL, import.meta.env.VITE_SUPABASE_ANON_KEY)
    : null
const EXTENSIONS = new Set(['pdf', 'xlsx', 'xls', 'csv', 'docx', 'txt', 'md'])

function makeInitialChats() {
  return [createChat()]
}

function fileBadge(fileType) {
  const ft = String(fileType || '').toLowerCase()
  if (ft === 'pdf') return 'PDF'
  if (ft === 'xlsx' || ft === 'xls') return 'XLS'
  if (ft === 'csv') return 'CSV'
  if (ft === 'docx') return 'DOC'
  if (ft === 'md') return 'MD'
  return 'TXT'
}

function SourceSection({ citations, messageIndex, onJumpReady }) {
  const groups = useMemo(() => groupCitations(citations), [citations])
  if (groups.length === 0) return null
  const totalCount = citations.length
  const anyTabular = groups.some((g) => g.isTabular)

  return (
    <div className="sources">
      <div className="sources-heading">
        <Link2 size={14} />
        <span>
          Sources · {totalCount} {anyTabular ? (totalCount === 1 ? 'record' : 'records') : totalCount === 1 ? 'excerpt' : 'excerpts'}
        </span>
      </div>
      <div className="source-groups">
        {groups.map((group) => (
          <details
            className="source-group"
            key={group.groupKey}
            open={groups.length <= 3}
            ref={(el) => onJumpReady?.(group, el)}
          >
            <summary className="source-group-summary">
              <div className="source-group-title">
                <strong>{group.heading}</strong>
                <span className="source-group-meta">
                  {group.fileName}
                  {group.sheetName ? ` · ${group.sheetName}` : ''}
                </span>
              </div>
              <span className="source-count-pill">
                {group.items.length} {group.isTabular ? (group.items.length === 1 ? 'row' : 'rows') : group.items.length === 1 ? 'hit' : 'hits'}
              </span>
              <ChevronDown size={15} className="chevron-icon" />
            </summary>
            <div className="source-group-body">
              {group.items.map((c) => (
                <div className="source-item" id={`source-${messageIndex}-${c.key}`} key={c.key}>
                  <div className="source-item-head">
                    <span className="source-key">{c.key}</span>
                    <span className="source-loc">
                      {c.row_number != null ? `Row ${c.row_number}` : c.location_label}
                    </span>
                  </div>
                  {Array.isArray(c.fields) && c.fields.length > 0 ? (
                    <dl className="field-grid">
                      {c.fields.map((f) => (
                        <div className="field-cell" key={f.label}>
                          <dt>{f.label}</dt>
                          <dd>{f.value}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <p className="source-prose">{c.content}</p>
                  )}
                </div>
              ))}
            </div>
          </details>
        ))}
      </div>
    </div>
  )
}

export default function App() {
  const [documents, setDocuments] = useState([])
  const [chats, setChats] = useState(makeInitialChats)
  const [activeChatId, setActiveChatId] = useState(() => chats[0].id)
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [connected, setConnected] = useState(false)
  const [search, setSearch] = useState('')
  const [drag, setDrag] = useState(false)
  const [scopeOpen, setScopeOpen] = useState(false)
  const [confirmClear, setConfirmClear] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'light');
  const [session, setSession] = useState(null)
  const [authReady, setAuthReady] = useState(!supabase)
  const [authMode, setAuthMode] = useState('signin')
  const [emailInput, setEmailInput] = useState('')
  const [passwordInput, setPasswordInput] = useState('')
  const [authError, setAuthError] = useState('')
  const [authNotice, setAuthNotice] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [googleEnabled, setGoogleEnabled] = useState(false)

  const authToken = session?.access_token || ''

  // Sync theme to HTML attribute and persist
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme === 'bw' ? 'bw' : 'light');
    localStorage.setItem('theme', theme);
  }, [theme]);
  const inputRef = useRef(null)
  const scrollRef = useRef(null)
  const groupRefs = useRef(new Map())

  const activeChat = useMemo(
    () => chats.find((c) => c.id === activeChatId) || chats[0],
    [chats, activeChatId]
  )
  const scope = useMemo(() => resolveScopeDocs(documents, activeChat), [documents, activeChat])
  const scopedIdSet = useMemo(() => new Set(scope.docs.map((d) => d.id)), [scope.docs])
  const visibleDocuments = useMemo(
    () => documents.filter((doc) => doc.file_name.toLowerCase().includes(search.toLowerCase())),
    [documents, search]
  )
  const typeCounts = useMemo(() => {
    const counts = {}
    for (const group of TYPE_GROUPS) {
      counts[group.id] = documents.filter((d) =>
        group.extensions.includes(String(d.file_type || '').toLowerCase())
      ).length
    }
    return counts
  }, [documents])

  useEffect(() => {
    if (!supabase) return
    let active = true
    supabase.auth.getSession().then(({ data }) => {
      if (!active) return
      setSession(data?.session || null)
      setAuthReady(true)
    })
    const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession || null)
      setAuthReady(true)
    })
    fetch(`${import.meta.env.VITE_SUPABASE_URL}/auth/v1/settings`, {
      headers: { apikey: import.meta.env.VITE_SUPABASE_ANON_KEY },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((cfg) => {
        if (active && cfg?.external?.google) setGoogleEnabled(true)
      })
      .catch(() => {})
    return () => {
      active = false
      listener?.subscription?.unsubscribe()
    }
  }, [])

  async function api(path, options = {}) {
    const res = await fetch(`${API}${path}`, {
      ...options,
      headers: {
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
        ...options.headers,
      },
    })
    const data = await res.json().catch(() => ({}))
    if (res.status === 401) {
      if (supabase) await supabase.auth.signOut().catch(() => {})
      setSession(null)
      setConnected(false)
      throw new Error(data.detail || 'Session expired. Please sign in again.')
    }
    if (!res.ok) {
      const err = new Error(data.detail || `Request failed (${res.status})`)
      err.status = res.status
      throw err
    }
    return data
  }

  async function saveChatToDb(chat) {
    if (!authToken || !chat?.id) return
    try {
      await api(`/chats/${chat.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          title: chat.title || 'New chat',
          messages: chat.messages || [],
          document_ids: chat.documentIds || [],
          file_types: chat.fileTypes || [],
        }),
      })
    } catch {
      // Keep UI responsive even if chat persistence is temporarily unavailable.
    }
  }

  async function deleteChatFromDb(chatId) {
    if (!authToken || !chatId) return
    try {
      await api(`/chats/${chatId}`, { method: 'DELETE' })
    } catch {
      // Ignore transient delete failures.
    }
  }

  async function refresh() {
    if (!authToken) return
    try {
      const [list, savedChats] = await Promise.all([
        api('/documents'),
        api('/chats').catch(() => null),
      ])
      setDocuments(list)
      setError('')
      setConnected(true)
      const validIds = new Set(list.map((d) => d.id))
      if (Array.isArray(savedChats) && savedChats.length > 0) {
        const sanitized = savedChats.map((c) => ({
          ...c,
          documentIds: (c.documentIds || []).filter((id) => validIds.has(id)),
        }))
        setChats(sanitized)
        setActiveChatId((prevId) =>
          sanitized.some((c) => c.id === prevId) ? prevId : sanitized[0].id
        )
      } else {
        const fresh = createChat()
        setChats([fresh])
        setActiveChatId(fresh.id)
      }
    } catch (e) {
      setConnected(false)
      setError(e.message)
    }
  }

  async function handleEmailAuth(event) {
    event.preventDefault()
    if (!supabase || !emailInput.trim() || !passwordInput || authBusy) return
    setAuthBusy(true)
    setAuthError('')
    setAuthNotice('')
    try {
      if (authMode === 'signup') {
        const { data, error: signUpErr } = await supabase.auth.signUp({
          email: emailInput.trim(),
          password: passwordInput,
        })
        if (signUpErr) throw signUpErr
        if (!data.session) {
          setAuthNotice('Account created! Check your email to confirm, then sign in.')
          setAuthMode('signin')
        }
      } else {
        const { error: signInErr } = await supabase.auth.signInWithPassword({
          email: emailInput.trim(),
          password: passwordInput,
        })
        if (signInErr) throw signInErr
      }
      setPasswordInput('')
    } catch (e) {
      setAuthError(e.message || 'Authentication failed.')
    } finally {
      setAuthBusy(false)
    }
  }

  async function handleGoogleLogin() {
    if (!supabase || authBusy) return
    setAuthBusy(true)
    setAuthError('')
    setAuthNotice('')
    try {
      const { data, error: oauthErr } = await supabase.auth.signInWithOAuth({
        provider: 'google',
        options: {
          redirectTo: window.location.origin,
          skipBrowserRedirect: true,
        },
      })
      if (oauthErr) throw oauthErr
      if (!data?.url) throw new Error('Google sign-in is not enabled on Supabase.')
      const check = await fetch(data.url, { method: 'GET' }).catch(() => null)
      if (check && check.status >= 400) {
        throw new Error('Google sign-in is not enabled in Supabase Auth Providers yet.')
      }
      window.location.assign(data.url)
    } catch (e) {
      setAuthError(e.message || 'Could not start Google sign-in.')
      setAuthBusy(false)
    }
  }

  async function handleLogout() {
    if (supabase) await supabase.auth.signOut().catch(() => {})
    setSession(null)
    setConnected(false)
    setDocuments([])
    const fresh = createChat()
    setChats([fresh])
    setActiveChatId(fresh.id)
    setScopeOpen(false)
    setConfirmClear(false)
    setError('')
  }

  useEffect(() => {
    if (authToken) {
      setDocuments([])
      refresh()
    }
  }, [session?.user?.id, authToken])

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [activeChat?.messages?.length, busy])

  useEffect(() => {
    function onKeyDown(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (!busy) inputRef.current?.click()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [busy])

  function updateActiveChat(updater) {
    setChats((prev) =>
      prev.map((c) => {
        if (c.id !== activeChat.id) return c
        const updated = updater(c)
        saveChatToDb(updated)
        return updated
      })
    )
  }

  function handleNewChat() {
    const fresh = createChat()
    setChats((prev) => [fresh, ...prev])
    setActiveChatId(fresh.id)
    saveChatToDb(fresh)
    setConfirmClear(false)
    setError('')
    setSidebarOpen(false)
    if (documents.length > 0) setScopeOpen(true)
  }

  function handleSelectChat(chatId) {
    setActiveChatId(chatId)
    setConfirmClear(false)
    setSidebarOpen(false)
  }

  function handleDeleteChat(chatId) {
    deleteChatFromDb(chatId)
    setChats((prev) => {
      const next = removeChat(prev, activeChatId, chatId)
      setActiveChatId(next.activeChatId)
      return next.chats
    })
    setConfirmClear(false)
  }

  function handleClearHistory() {
    setChats((prev) => {
      const next = clearChatHistory(prev, activeChat.id)
      const cleared = next.find((c) => c.id === activeChat.id)
      if (cleared) saveChatToDb(cleared)
      return next
    })
    setConfirmClear(false)
  }

  function toggleDocFilter(docId) {
    updateActiveChat((c) => {
      const current = new Set(c.documentIds || [])
      if (current.has(docId)) current.delete(docId)
      else current.add(docId)
      return { ...c, documentIds: [...current] }
    })
  }

  function toggleTypeFilter(group) {
    updateActiveChat((c) => ({
      ...c,
      fileTypes: toggleTypeGroup(c.fileTypes, group),
    }))
  }

  function resetScopeFilters() {
    updateActiveChat((c) => ({ ...c, documentIds: [], fileTypes: [] }))
  }

  async function upload(file) {
    if (!file || busy) return
    setError('')
    const ext = file.name.split('.').pop()?.toLowerCase()
    if (!EXTENSIONS.has(ext)) {
      setError('Choose a PDF, Excel, CSV, Word, TXT, or Markdown file.')
      return
    }
    if (file.size > 20 * 1024 * 1024) {
      setError('The file limit is 20 MB.')
      return
    }
    if (!supabase) {
      setError('Add the public Supabase URL and anon key to frontend/.env.')
      return
    }
    setBusy('Uploading document…')
    try {
      const signed = await api('/uploads/sign', { method: 'POST', body: JSON.stringify({ file_name: file.name }) })
      const { error: uploadError } = await supabase.storage
        .from(signed.bucket)
        .uploadToSignedUrl(signed.path, signed.token, file, {
          contentType: file.type || 'application/octet-stream',
        })
      if (uploadError) throw uploadError
      setBusy('Reading and indexing your document…')
      await api('/ingest', { method: 'POST', body: JSON.stringify({ file_name: file.name, storage_path: signed.path }) })
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy('')
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  async function removeDoc(doc) {
    if (busy || !window.confirm(`Delete ${doc.file_name} and its indexed content?`)) return
    const prevDocs = documents
    const prevChats = chats
    setDocuments((curr) => curr.filter((d) => d.id !== doc.id))
    setChats((curr) =>
      curr.map((c) => ({
        ...c,
        documentIds: (c.documentIds || []).filter((id) => id !== doc.id),
      }))
    )
    setError('')
    try {
      await api(`/documents/${doc.id}`, { method: 'DELETE' })
    } catch (e) {
      if (e.status === 404) return
      setDocuments(prevDocs)
      setChats(prevChats)
      setError(e.message)
    }
  }

  async function ask(event) {
    event.preventDefault()
    const question = query.trim()
    if (!question || busy || scope.docs.length === 0) return
    const targetChatId = activeChat.id
    const payloadDocIds = activeChat.documentIds?.length ? activeChat.documentIds : null
    const payloadFileTypes = activeChat.fileTypes?.length ? activeChat.fileTypes : null

    setQuery('')
    setError('')
    setConfirmClear(false)
    setScopeOpen(false)
    setChats((prev) =>
      prev.map((c) => {
        if (c.id !== targetChatId) return c
        const title = c.messages.length === 0 ? question.slice(0, 44) : c.title
        return { ...c, title, messages: [...c.messages, { role: 'user', text: question }] }
      })
    )
    setBusy('Searching selected sources…')
    try {
      const result = await api('/ask', {
        method: 'POST',
        body: JSON.stringify({
          question,
          document_ids: payloadDocIds,
          file_types: payloadFileTypes,
        }),
      })
      setChats((prev) =>
        prev.map((c) => {
          if (c.id !== targetChatId) return c
          const updated = {
            ...c,
            messages: [
              ...c.messages,
              { role: 'assistant', text: result.answer, citations: result.citations },
            ],
          }
          saveChatToDb(updated)
          return updated
        })
      )
    } catch (e) {
      setChats((prev) =>
        prev.map((c) =>
          c.id === targetChatId
            ? {
                ...c,
                messages: [
                  ...c.messages,
                  {
                    role: 'assistant',
                    text: `Sorry, I couldn't complete that request: ${e.message}`,
                    citations: [],
                  },
                ],
              }
            : c
        )
      )
    } finally {
      setBusy('')
    }
  }

  function handleCitationClick(msgIdx, citationKey) {
    const key = `${msgIdx}:${citationKey}`
    const groupEl = groupRefs.current.get(key)
    if (groupEl) groupEl.open = true
  }

  const activeTypeChips = TYPE_GROUPS.filter((g) =>
    g.extensions.every((ext) => (activeChat?.fileTypes || []).includes(ext))
  )
  const activeDocChips = documents.filter((d) => (activeChat?.documentIds || []).includes(d.id))

  if (!authReady) {
    return (
      <div className="auth-screen">
        <div className="auth-card">
          <div className="brand auth-brand">
            <div className="brand-mark">
              <BookOpenText size={19} />
            </div>
            <span>
              docucite<span className="brand-dot">.</span>
            </span>
          </div>
          <p>Loading your workspace…</p>
        </div>
      </div>
    )
  }

  if (!authToken) {
    return (
      <div className="auth-screen">
        <div className="auth-topbar">
          <button
            type="button"
            className="theme-toggle-btn"
            onClick={() => setTheme((t) => (t === 'bw' ? 'light' : 'bw'))}
            aria-label={`Switch to ${theme === 'bw' ? 'Light' : 'Black & White High Contrast'} theme`}
            title={`Switch to ${theme === 'bw' ? 'Light mode' : 'Black & White High Contrast mode'}`}
          >
            {theme === 'bw' ? <Sun size={15} /> : <Moon size={15} />}
            <span>{theme === 'bw' ? 'Light' : 'B&W Mode'}</span>
          </button>
        </div>
        <form className="auth-card" onSubmit={handleEmailAuth}>
          <div className="brand auth-brand">
            <div className="brand-mark">
              <BookOpenText size={19} />
            </div>
            <span>
              docucite<span className="brand-dot">.</span>
            </span>
          </div>
          <h1>{authMode === 'signup' ? 'Create your DocuCite account' : 'Sign in to DocuCite'}</h1>
          <p>Your documents and chat history are private to your account.</p>

          {googleEnabled && (
            <>
              <button
                type="button"
                className="google-btn"
                onClick={handleGoogleLogin}
                disabled={authBusy || !supabase}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
                  <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                  <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                  <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                  <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
                </svg>
                <span>Continue with Google</span>
              </button>

              <div className="auth-divider"><span>or with email</span></div>
            </>
          )}

          <div className="auth-field">
            <Mail size={15} />
            <input
              type="email"
              value={emailInput}
              onChange={(e) => setEmailInput(e.target.value)}
              placeholder="Email address"
              autoFocus
              disabled={authBusy}
            />
          </div>
          <div className="auth-field">
            <Lock size={15} />
            <input
              type="password"
              value={passwordInput}
              onChange={(e) => setPasswordInput(e.target.value)}
              placeholder="Password (min 6 characters)"
              disabled={authBusy}
            />
          </div>
          {authError && <div className="error-banner">{authError}</div>}
          {authNotice && <div className="notice-banner">{authNotice}</div>}
          <button
            type="submit"
            className="new-chat-btn auth-submit"
            disabled={authBusy || !emailInput.trim() || passwordInput.length < 6}
          >
            {authBusy ? <LoaderCircle size={15} className="spin" /> : <ArrowRight size={15} />}
            <span>{authBusy ? 'Please wait…' : authMode === 'signup' ? 'Create account' : 'Sign in'}</span>
          </button>

          <button
            type="button"
            className="auth-switch"
            onClick={() => {
              setAuthMode((m) => (m === 'signin' ? 'signup' : 'signin'))
              setAuthError('')
              setAuthNotice('')
            }}
          >
            {authMode === 'signin' ? "Don't have an account? Create one" : 'Already have an account? Sign in'}
          </button>
        </form>
      </div>
    )
  }

  return (
    <div className="app-shell">
      {sidebarOpen && <div className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} />}
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="sidebar-header">
          <div className="brand">
            <div className="brand-mark">
              <BookOpenText size={19} />
            </div>
            <span>
              docucite<span className="brand-dot">.</span>
            </span>
          </div>
          <button
            type="button"
            className="icon-btn mobile-only"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close sidebar"
          >
            <X size={18} />
          </button>

            
        </div>

        <button type="button" className="new-chat-btn" onClick={handleNewChat} disabled={!!busy}>
          <Plus size={16} /> New chat
        </button>
            

        <div className="sidebar-block">
          <div className="section-heading">
            <span>Chats</span>
            <span>{chats.length}</span>
          </div>
          <div className="chat-list">
            {chats.map((chat) => (
              <div className={`chat-row ${chat.id === activeChat.id ? 'selected' : ''}`} key={chat.id}>
                <button
                  type="button"
                  className="chat-select"
                  onClick={() => handleSelectChat(chat.id)}
                  title={chat.title}
                >
                  <MessageSquare size={14} />
                  <span className="truncate">{chat.title}</span>
                </button>
            
                {chats.length > 1 && (
                  <button
                    type="button"
                    className="row-action-btn"
                    onClick={() => handleDeleteChat(chat.id)}
                    aria-label={`Remove chat: ${chat.title}`}
                    title="Remove chat"
                  >
                    <X size={13} />
                  </button>
            
                )}
              </div>
            ))}
          </div>
        </div>

        <div className="sidebar-block library-block">
          <div className="section-heading">
            <span>Library</span>
            <span>{documents.length} files</span>
          </div>
          <button
            type="button"
            className="upload-button"
            onClick={() => inputRef.current?.click()}
            disabled={!!busy}
          >
            <UploadCloud size={15} /> Add documents <span className="shortcut-hint">⌘K</span>
          </button>
            
          <input
            ref={inputRef}
            className="hidden"
            type="file"
            accept=".pdf,.xlsx,.xls,.csv,.docx,.txt,.md"
            onChange={(e) => upload(e.target.files?.[0])}
          />
          <div className="search-box">
            <Search size={14} />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter library…"
            />
          </div>
          <div className="document-list">
            {visibleDocuments.map((doc) => {
              const inScope = scopedIdSet.has(doc.id)
              return (
                <div className={`document-row ${inScope ? 'in-scope' : 'excluded'}`} key={doc.id}>
                  <button
                    type="button"
                    className="document-select"
                    onClick={() => toggleDocFilter(doc.id)}
                    title={
                      inScope
                        ? `${doc.file_name} (active in current chat — click to toggle)`
                        : `${doc.file_name} (excluded — click to include)`
                    }
                  >
                    <span className={`file-icon ${doc.file_type}`}>{fileBadge(doc.file_type)}</span>
                    <span className="truncate">{doc.file_name}</span>
                  </button>
            
                  <button
                    type="button"
                    className="row-action-btn delete-doc"
                    onClick={() => removeDoc(doc)}
                    aria-label={`Delete ${doc.file_name}`}
                    title="Delete document"
                  >
                    <Trash2 size={14} />
                  </button>
            
                </div>
              )
            })}
            {documents.length === 0 && (
              <p className="empty-hint">No documents uploaded yet.</p>
            )}
          </div>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn sidebar-toggle-btn mobile-only"
              onClick={() => setSidebarOpen((prev) => !prev)}
              aria-label={sidebarOpen ? 'Close sidebar' : 'Open sidebar'}
              title={sidebarOpen ? 'Close sidebar' : 'Open sidebar'}
            >
              <Menu size={18} />
            </button>

            <button
              type="button"
              className="topbar-new-chat-btn"
              onClick={handleNewChat}
              disabled={!!busy}
              title="Start a new chat"
            >
              <Plus size={15} />
              <span>New chat</span>
            </button>
            
            {activeChat.title && activeChat.title !== 'New chat' && (
              <span className="chat-title-bar truncate" title={activeChat.title}>
                {activeChat.title}
              </span>
            )}

            <button
              type="button"
              className={`scope-trigger ${scopeOpen ? 'active' : ''} ${scope.isFiltered ? 'filtered' : ''}`}
              onClick={() => setScopeOpen((prev) => !prev)}
              aria-expanded={scopeOpen}
            >
              <SlidersHorizontal size={13} />
              <span>{scope.label}</span>
              <ChevronDown size={13} />
            </button>
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className="theme-toggle-btn"
              onClick={() => setTheme((t) => (t === 'bw' ? 'light' : 'bw'))}
              aria-label={`Switch to ${theme === 'bw' ? 'Light' : 'Black & White High Contrast'} theme`}
              title={`Switch to ${theme === 'bw' ? 'Light mode' : 'Black & White High Contrast mode'}`}
            >
              {theme === 'bw' ? <Sun size={15} /> : <Moon size={15} />}
              <span>{theme === 'bw' ? 'Light' : 'B&W Mode'}</span>
            </button>

            {activeChat.messages.length > 0 &&
              (!confirmClear ? (
                <button
                  type="button"
                  className="ghost-btn"
                  onClick={() => setConfirmClear(true)}
                  disabled={!!busy}
                >
                  <Eraser size={14} />
                  <span>Clear history</span>
                </button>
              ) : (
                <div className="confirm-inline" role="group" aria-label="Confirm clear chat history">
                  <span>Clear chat?</span>
                  <button type="button" className="confirm-cancel" onClick={() => setConfirmClear(false)}>
                    Cancel
                  </button>
                  <button type="button" className="confirm-danger" onClick={handleClearHistory}>
                    Clear
                  </button>
                </div>
              ))}
            <span className={`top-pill ${connected ? '' : 'offline'}`}>
              <span className="status-dot" />
              <span className="pill-label">{connected ? 'Sources connected' : error ? 'Disconnected' : 'Connecting…'}</span>
            </span>
            <button
              type="button"
              className="ghost-btn"
              onClick={handleLogout}
              title={`Sign out (${session?.user?.email || 'account'})`}
              aria-label="Sign out"
            >
              <LogOut size={14} />
              <span>Sign out</span>
            </button>
          </div>
        </header>

        {(scopeOpen || scope.isFiltered) && (
          <section className="scope-panel" aria-label="Document selection and filters">
            {scopeOpen ? (
              <div className="scope-editor">
                <div className="scope-editor-row">
                  <span className="scope-label">Document types</span>
                  <div className="chip-row">
                    <button
                      type="button"
                      className={`filter-chip ${!scope.isFiltered ? 'selected' : ''}`}
                      onClick={resetScopeFilters}
                    >
                      <Layers3 size={13} /> All documents ({documents.length})
                    </button>
            
                    {TYPE_GROUPS.map((group) => {
                      const active = group.extensions.every((ext) =>
                        (activeChat.fileTypes || []).includes(ext)
                      )
                      return (
                        <button
                          type="button"
                          key={group.id}
                          className={`filter-chip ${active ? 'selected' : ''}`}
                          onClick={() => toggleTypeFilter(group)}
                        >
                          {group.label}
                          <span className="chip-count">{typeCounts[group.id] || 0}</span>
                        </button>
            
                      )
                    })}
                  </div>
                </div>

                {documents.length > 0 && (
                  <div className="scope-editor-row">
                    <span className="scope-label">Select documents</span>
                    <div className="doc-picker-grid">
                      {documents.map((doc) => {
                        const checked = (activeChat.documentIds || []).includes(doc.id)
                        const includedViaType = !checked && scopedIdSet.has(doc.id) && scope.isFiltered
                        return (
                          <label
                            className={`doc-check ${checked ? 'checked' : ''} ${includedViaType ? 'via-type' : ''}`}
                            key={doc.id}
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleDocFilter(doc.id)}
                            />
                            <FileText size={13} />
                            <span className="truncate">{doc.file_name}</span>
                            <span className="doc-ext">{fileBadge(doc.file_type)}</span>
                          </label>
                        )
                      })}
                    </div>
                  </div>
                )}

                <div className="scope-editor-foot">
                  <span className="scope-summary">
                    {scope.docs.length === 0
                      ? 'No uploaded documents match your filter.'
                      : `Retrieving only from ${scope.docs.length} of ${documents.length} uploaded document${documents.length === 1 ? '' : 's'}.`}
                  </span>
                  <button type="button" className="done-btn" onClick={() => setScopeOpen(false)}>
                    Done
                  </button>
            
                </div>
              </div>
            ) : (
              <div className="scope-strip">
                <span className="scope-strip-title">Active sources:</span>
                <div className="chip-row">
                  {activeTypeChips.map((group) => (
                    <button
                      type="button"
                      key={group.id}
                      className="active-pill"
                      onClick={() => toggleTypeFilter(group)}
                      title={`Remove ${group.label} filter`}
                    >
                      <span>Type: {group.label}</span>
                      <X size={12} />
                    </button>
            
                  ))}
                  {activeDocChips.map((doc) => (
                    <button
                      type="button"
                      key={doc.id}
                      className="active-pill"
                      onClick={() => toggleDocFilter(doc.id)}
                      title={`Exclude ${doc.file_name}`}
                    >
                      <span className="truncate">{doc.file_name}</span>
                      <X size={12} />
                    </button>
            
                  ))}
                </div>
                <button type="button" className="link-btn" onClick={resetScopeFilters}>
                  Reset
                </button>
            
              </div>
            )}
          </section>
        )}

        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
            <button type="button" onClick={() => setError('')} aria-label="Dismiss">
              <X size={15} />
            </button>
            
          </div>
        )}

        <div className="chat-scroll">
          {activeChat.messages.length === 0 ? (
            <div className="welcome">
              <div className="hero-icon">
                <Sparkles size={22} />
              </div>
              <h1>Ask your documents anything.</h1>
              <div
                className={`drop-zone ${drag ? 'dragging' : ''}`}
                onDragOver={(e) => {
                  e.preventDefault()
                  if (!busy) setDrag(true)
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDrag(false)
                  upload(e.dataTransfer.files?.[0])
                }}
              >
                <div className="drop-icon">
                  <UploadCloud size={21} />
                </div>
                <strong>
                  Drop a document here, or{' '}
                  <button type="button" onClick={() => inputRef.current?.click()} disabled={!!busy}>
                    browse files
                  </button>
            
                </strong>
                <small>PDF, Word, Excel, CSV, TXT, Markdown · up to 20 MB</small>
              </div>
              <div className="suggestions">
                <button type="button" onClick={() => setQuery('Summarize the key points across the selected documents')}>
                  Summarize key points <ArrowRight size={14} />
                </button>
            
                <button type="button" onClick={() => setQuery('List the key numbers, dates, and takeaways from the selected documents')}>
                  List key figures & dates <ArrowRight size={14} />
                </button>
            
              </div>
            </div>
          ) : (
            <div className="conversation">
              {activeChat.messages.map((message, index) => (
                <div className={`message ${message.role}`} key={index}>
                  {message.role === 'assistant' && (
                    <div className="avatar">
                      <Sparkles size={15} />
                    </div>
                  )}
                  <div className="message-body">
                    <div className="message-author">{message.role === 'user' ? 'You' : 'DocuCite'}</div>
                    <div className="message-text">
                      {splitCitationParts(message.text, message.citations).map(({ part, citation }, i) =>
                        citation ? (
                          <a
                            className="inline-citation"
                            key={i}
                            href={`#source-${index}-${citation.key}`}
                            title={`${citation.customer_label ? `${citation.customer_label} — ` : ''}${citation.file_name} (${citation.location_label})`}
                            onClick={() => handleCitationClick(index, citation.key)}
                          >
                            {part}
                          </a>
                        ) : (
                          <span key={i}>{part}</span>
                        )
                      )}
                    </div>
                    {message.citations?.length > 0 && (
                      <SourceSection
                        citations={message.citations}
                        messageIndex={index}
                        onJumpReady={(group, el) => {
                          if (!el) return
                          for (const item of group.items) {
                            groupRefs.current.set(`${index}:${item.key}`, el)
                          }
                        }}
                      />
                    )}
                  </div>
                </div>
              ))}
              {busy && (
                <div className="message assistant">
                  <div className="avatar">
                    <Sparkles size={15} />
                  </div>
                  <div className="loading-label">
                    <LoaderCircle className="spin" size={16} />
                    <span>{busy}</span>
                  </div>
                </div>
              )}
              <div ref={scrollRef} />
            </div>
          )}
        </div>

        <div className="composer-wrap">
          <form className="composer" onSubmit={ask}>
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={
                documents.length === 0
                  ? 'Add a document to start asking…'
                  : scope.docs.length === 0
                    ? 'Select at least one matching document above…'
                    : `Ask about ${scope.docs.length === documents.length ? 'your documents' : `${scope.docs.length} selected document${scope.docs.length === 1 ? '' : 's'}`}…`
              }
              disabled={scope.docs.length === 0 || !!busy}
            />
            <button
              aria-label="Send question"
              type="submit"
              disabled={!query.trim() || !!busy || scope.docs.length === 0}
            >
              <ArrowRight size={18} />
            </button>
            
          </form>
          <div className="composer-foot">
            <span className="tabular">
              {scope.docs.length} of {documents.length} documents active
            </span>
          </div>
        </div>
      </main>
      <Analytics />
    </div>
  )
}

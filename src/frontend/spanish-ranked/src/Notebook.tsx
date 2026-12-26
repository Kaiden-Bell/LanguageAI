import { useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { flushSync } from 'react-dom'
import { api, ApiError, type NotebookEntry, type SentencePart } from './api'
import { dayLabel } from './dates'
import LoadError from './LoadError'
import { usePages } from './usePages'
import { WordDetail } from './Word'
import { AddWords, WordRows } from './WordBank'
import './Notebook.css'

type OpenWord = (id: number, form?: string | null) => void

/** A sentence of the learner's, with each word they keep leading to its page. */
function Sentence({ parts, onOpen }: { parts: SentencePart[]; onOpen: OpenWord }) {
  return (
    <p className="n-sentence" lang="es">
      {parts.map((p, i) => {
        if (!p.entry_id) return p.text
        const open = () => onOpen(p.entry_id!)
        // Not a <button>: those can't share a line break with the comma after them.
        return (
          <span key={i} role="button" tabIndex={0} className={`n-word${p.lit ? ' lit' : ''}`} onClick={open}
            onKeyDown={(e: KeyboardEvent) => {
              if (e.key !== 'Enter' && e.key !== ' ') return
              e.preventDefault()
              open()
            }}>{p.text}</span>
        )
      })}
    </p>
  )
}

/** Corrections in place. Empty meanings go back to the dictionary's. */
function EditEntry({ entry: e, onSaved, onClose, onDelete }: {
  entry: NotebookEntry
  onSaved: () => void
  onClose: () => void
  onDelete: () => void
}) {
  const [sentences, setSentences] = useState(() => e.sentences.map((parts) => parts.map((p) => p.text).join('')))
  const [meanings, setMeanings] = useState(() => e.words.map((w) => w.meaning ?? ''))
  const [texts, setTexts] = useState(() => e.words.map((w) => w.text))
  // A phrase saved as separate words has no text of its own to correct.
  const editable = e.words.map((w) => e.words.filter((x) => x.term_id === w.term_id).length === 1)
  const [context, setContext] = useState(e.context_text)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function save(event: FormEvent) {
    event.preventDefault()
    const kept = sentences.map((s) => s.trim()).filter(Boolean)
    if (!kept.length) return setError('Keep at least one sentence. It is what comes back as a question.')
    if (texts.some((t) => !t.trim())) return setError('A word can’t be empty.')
    setSaving(true)
    setError(null)
    try {
      await api.editSession(e.id, {
        sentences: kept,
        context_text: context,
        terms: e.words.flatMap((w, i) => (texts[i].trim() === w.text ? [] : [{ term_id: w.term_id, text: texts[i].trim() }])),
        // Only what changed: sending a dictionary's meaning back would make it look like the learner's own.
        meanings: e.words.flatMap((w, i) => meanings[i].trim() === (w.meaning ?? '') ? []
          : [{ term_id: w.term_id, entry_id: w.entry_id, meaning: meanings[i].trim() }]),
      })
      onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.messages.join(' ') : 'Could not save.')
      setSaving(false)
    }
  }

  const set = (list: string[], i: number, value: string) => list.map((old, j) => (i === j ? value : old))
  return (
    <form className="n-edit" aria-label="Edit entry" onSubmit={save} onKeyDown={(event) => event.key === 'Escape' && onClose()}>
      {sentences.map((s, i) => (
        <label key={i}><span>{sentences.length > 1 ? `Sentence ${i + 1}` : 'Sentence'}</span>
          <input className="q-write s-line" lang="es" value={s} maxLength={300} autoComplete="off" autoFocus={i === 0}
            onChange={(event) => setSentences(set(sentences, i, event.target.value))} />
        </label>
      ))}
      {e.words.map((_, i) => (
        <div key={i} className={editable[i] ? 'n-edit-pair' : undefined}>
          {editable[i] && (
            <label><span>Word or phrase</span>
              <input className="q-write s-line" lang="es" value={texts[i]} maxLength={200} autoComplete="off"
                onChange={(event) => setTexts(set(texts, i, event.target.value))} />
            </label>
          )}
          <label><span>What <span lang="es" className="n-edit-word">{texts[i].trim() || 'it'}</span> means</span>
            <input className="q-write s-line en" value={meanings[i]} maxLength={200} autoComplete="off"
              onChange={(event) => setMeanings(set(meanings, i, event.target.value))} />
          </label>
        </div>
      ))}
      <label><span>Where you came across it</span>
        <input className="q-write s-line en" value={context} maxLength={2000} autoComplete="off"
          onChange={(event) => setContext(event.target.value)} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions">
        <button className="btn primary" type="submit" disabled={saving}>{saving ? 'Saving…' : 'Save'}</button>
        <button className="btn ghost" type="button" onClick={onClose} disabled={saving}>Cancel</button>
        <button className="btn ghost n-edit-delete" type="button" onClick={onDelete} disabled={saving}>Delete entry</button>
      </div>
    </form>
  )
}

/** A meaning kept covered until it is asked for. The same button covers it again. */
function Covered({ word, meaning }: { word: string; meaning: string }) {
  const [shown, setShown] = useState(false)
  return (
    <button className={`n-cover${shown ? ' shown' : ''}`} aria-label={shown ? `${word}: ${meaning}. Hide` : `Reveal what ${word} means`}
      onClick={() => setShown(!shown)}>{shown ? meaning : 'Reveal'}</button>
  )
}

function Entry({ entry: e, covered, onOpen, onEdited, onDeleted }: {
  entry: NotebookEntry
  covered: boolean
  onOpen: OpenWord
  onEdited: () => void
  onDeleted: (message: string) => void
}) {
  const [mode, setMode] = useState<'read' | 'edit' | 'delete'>('read')
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const edit = useRef<HTMLButtonElement>(null)

  const close = () => {
    flushSync(() => setMode('read'))
    edit.current?.focus()
  }

  async function remove() {
    setDeleting(true)
    try {
      const r = await api.deleteSession(e.id)
      const words = r.entries_removed > 0 ? `, and ${r.entries_removed} ${r.entries_removed === 1 ? 'word' : 'words'} only it had added` : ''
      onDeleted(`Entry deleted${r.xp_removed > 0 ? `: ${r.xp_removed} XP taken back` : ''}${words}.`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not delete the entry.')
      setDeleting(false)
    }
  }

  if (mode === 'edit')
    return (
      <article className="n-entry">
        <EditEntry entry={e} onClose={close} onDelete={() => setMode('delete')} onSaved={() => {
          close()
          onEdited()
        }} />
      </article>
    )
  const what = `${e.activity_type.charAt(0) + e.activity_type.slice(1).toLowerCase()}, ${e.duration_minutes} min`
  return (
    <article className="n-entry">
      {e.sentences.map((parts, i) => <Sentence key={i} parts={parts} onOpen={onOpen} />)}
      <ul className="n-words" aria-label="What you picked up">
        {e.words.map((w, i) => (
          <li key={i}>
            {w.entry_id
              ? <button className={`n-term${w.lit ? ' lit' : ''}`} lang="es" onClick={() => onOpen(w.entry_id!)}>{w.text}</button>
              : <span lang="es">{w.text}</span>}
            {w.meaning && (covered ? <Covered word={w.text} meaning={w.meaning} /> : <span className="n-meaning">{w.meaning}</span>)}
          </li>
        ))}
      </ul>
      {mode === 'delete' ? (
        <div className="n-confirm" role="group" aria-label="Confirm delete">
          <p>Delete this entry? The XP it earned is taken back, and words that only came from it leave your notebook. Quiz results stay. This can’t be undone.</p>
          {error && <p className="error" role="alert">{error}</p>}
          <div className="actions">
            <button className="btn danger-btn" onClick={remove} disabled={deleting}>{deleting ? 'Deleting…' : 'Delete entry'}</button>
            <button className="btn ghost" autoFocus onClick={close} disabled={deleting}>Keep it</button>
          </div>
        </div>
      ) : (
        <p className="n-meta num">
          <span>{e.context_text ? `${e.context_text} · ${what}` : what}</span>
          <span className="n-actions">
            <button ref={edit} onClick={() => setMode('edit')}>Edit<span className="sr"> this entry</span></button>
            <button className="n-delete" onClick={() => setMode('delete')}>Delete<span className="sr"> this entry</span></button>
          </span>
        </p>
      )}
    </article>
  )
}

function Days({ q, refresh, covered, onCover, onOpen, onEdited, onDeleted, onStudy }: {
  q: string
  refresh: number
  covered: boolean
  onCover: (covered: boolean) => void
  onOpen: OpenWord
  onEdited: () => void
  onDeleted: (message: string) => void
  onStudy: () => void
}) {
  const { page, error, retry, more, loadingMore, hasMore } = usePages<NotebookEntry, { total: number; items: NotebookEntry[] }>(
    (range, signal) => api.notebook({ q, ...range }, signal), q, { size: 20, max: 100, refresh, failed: 'Could not open your notebook.' })

  const failure = error && <LoadError message={error.message} onRetry={retry} />
  if (failure && !page) return failure
  if (!page) return <p className="status">Loading…</p>
  if (!page.total)
    return q ? <p className="status">Nothing matches “{q}”.</p> : (
      <div className="n-empty">
        <p>Your sentences will be here, day by day. The first one takes about ten seconds.</p>
        <button className="btn primary" onClick={onStudy}>Log study</button>
      </div>
    )

  const days: { label: string; entries: NotebookEntry[] }[] = []
  for (const e of page.items) {
    const label = dayLabel(e.created_at)
    if (days.at(-1)?.label === label) days.at(-1)!.entries.push(e)
    else days.push({ label, entries: [e] })
  }
  const lit = page.items.some((e) => e.words.some((w) => w.lit) || e.sentences.some((s) => s.some((p) => p.lit)))
  return (
    <>
      {!error?.more && failure}
      <div className="n-legend">
        {lit && <p><span className="lit">Golden words</span> are ones you recalled the last time they came up in a review.</p>}
        <label className="n-hide">
          <input type="checkbox" checked={covered} onChange={(e) => onCover(e.target.checked)} />
          Hide translations
        </label>
      </div>
      {days.map((d) => (
        <section className="n-day" key={d.label}>
          <h2>{d.label}</h2>
          <div>{d.entries.map((e) => (
            <Entry key={e.id} entry={e} covered={covered} onOpen={onOpen} onEdited={onEdited} onDeleted={onDeleted} />
          ))}</div>
        </section>
      ))}
      {error?.more && failure}
      {hasMore && <button className="btn" onClick={more} disabled={loadingMore}>{loadingMore ? 'Loading…' : 'Earlier days'}</button>}
    </>
  )
}

/** Everything the learner has kept: by day, as they wrote it, or by word. */
export default function Notebook({ initialId, onStudy }: { initialId?: number | null; onStudy: () => void }) {
  const [by, setBy] = useState<'day' | 'word'>(initialId ? 'word' : 'day')
  const [search, setSearch] = useState('')
  const [covered, setCovered] = useState(false)
  const [adding, setAdding] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [word, setWord] = useState<{ id: number; form?: string | null } | null>(initialId ? { id: initialId } : null)
  const left = useRef<{ y: number; at: Element | null }>({ y: 0, at: null })
  const q = search.trim()
  const reload = () => setRefresh((r) => r + 1)

  const open: OpenWord = (id, form) => {
    if (!word) left.current = { y: window.scrollY, at: document.activeElement }
    setNotice(null)
    setWord({ id, form })
  }
  const reading = word !== null
  useLayoutEffect(() => {
    window.scrollTo({ top: reading ? 0 : left.current.y })
    if (!reading && left.current.at instanceof HTMLElement) left.current.at.focus({ preventScroll: true })
  }, [reading])

  return (
    <>
      {word && (
        <div className="notebook">
          <WordDetail key={word.id} id={word.id} highlight={word.form ?? null} onOpen={open}
            onBack={() => {
              setWord(null)
              reload()
            }} />
        </div>
      )}
      {/* Kept while a word is open, so going back finds the same search, order and place. */}
      <div className="notebook" hidden={reading}>
        <header className="n-head">
          <h1>Notebook</h1>
          {!adding && <button className="btn" onClick={() => setAdding(true)}>Add words</button>}
        </header>
        {adding && (
          <AddWords onClose={() => setAdding(false)} onOpen={open} onAdded={() => {
            setBy('word')
            reload()
          }} />
        )}
        <div className="n-tools">
          <div className="seg" role="group" aria-label="Arrange">
            <button aria-pressed={by === 'day'} onClick={() => setBy('day')}>By day</button>
            <button aria-pressed={by === 'word'} onClick={() => setBy('word')}>By word</button>
          </div>
          <input type="search" aria-label="Search your notebook" placeholder="Search in Spanish or English" maxLength={100}
            value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        {notice && <p className="notice" role="status">{notice}</p>}
        {by === 'day' ? (
          <Days q={q} refresh={refresh} covered={covered} onCover={setCovered} onOpen={open} onStudy={onStudy} onEdited={reload} onDeleted={(message) => {
            setNotice(message)
            reload()
          }} />
        ) : (
          <WordRows q={q} refresh={refresh} onOpen={open} onStudy={onStudy} onAdd={() => setAdding(true)} />
        )}
      </div>
    </>
  )
}

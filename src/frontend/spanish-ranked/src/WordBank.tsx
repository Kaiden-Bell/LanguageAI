import { useState, type FormEvent, type KeyboardEvent, type SyntheticEvent } from 'react'
import { api, ApiError, type BankAddResult, type BankSummary } from './api'
import { PreviewChip } from './TermPreview'
import { Covered, HideTranslations } from './Covered'
import { STRENGTH_LABEL } from './labels'
import { usePages } from './usePages'
import LoadError from './LoadError'
import { useTermPreview } from './useTermPreview'

const PAGE = 50
const MAX_ADD = 50

type Kind = 'WORD' | 'PHRASE'
type Sort = 'recent' | 'alpha' | 'weak'

/** The line of a textarea the caret is on: that's the term the preview describes. */
function lineAtCaret(el: HTMLTextAreaElement): string {
  const before = el.value.slice(0, el.selectionStart)
  const start = before.lastIndexOf('\n') + 1
  const end = el.value.indexOf('\n', el.selectionStart)
  return el.value.slice(start, end === -1 ? undefined : end)
}

export function AddWords({ onAdded, onClose, onOpen }: {
  onAdded: () => void
  onClose: () => void
  onOpen: (id: number) => void
}) {
  const [text, setText] = useState('')
  const [line, setLine] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<BankAddResult | null>(null)
  const preview = useTermPreview(line, '', 450)
  const terms = text.split('\n').map((t) => t.trim()).filter(Boolean)
  const tooMany = terms.length > MAX_ADD
  const tooLong = terms.find((t) => t.length > 100)

  const track = (e: SyntheticEvent<HTMLTextAreaElement>) => setLine(lineAtCaret(e.currentTarget))

  async function submit(e?: FormEvent) {
    e?.preventDefault()
    if (!terms.length || tooMany || tooLong) return
    setBusy(true)
    setError(null)
    try {
      const out = await api.addToBank(terms)
      setResult(out)
      setText('')
      setLine('')
      if (out.added.length) onAdded()
    } catch (err) {
      setError(err instanceof ApiError ? err.messages.join(' ') : 'Could not add those words.')
    }
    setBusy(false)
  }

  // Ctrl/Cmd+Enter adds; plain Enter starts the next word.
  const keys = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit()
  }

  return (
    <section className="card add-words" aria-labelledby="aw">
      <form onSubmit={submit}>
        <div className="card-head">
          <h2 id="aw">Add words you know</h2>
          <button type="button" className="btn ghost" onClick={onClose}>Close</button>
        </div>
        <label className="field">
          <span>One word or phrase per line</span>
          <textarea value={text} rows={5} lang="es" autoFocus spellCheck={false}
            placeholder={'quieres\nla maleta\nte extraño - I miss you'}
            onChange={(e) => { setText(e.target.value); track(e) }} onSelect={track} onKeyDown={keys} />
        </label>
        <div className="aw-preview">{line.trim().length >= 2 && <PreviewChip preview={preview} />}</div>
        <p className="hint">
          Forms join their dictionary entry, so <span lang="es">quieres</span> goes under <span lang="es">querer</span>.
          Add your own meaning after a dash. Meanings, examples and conjugations are filled in for you.
        </p>
        {tooMany && <p className="error" role="alert">Up to {MAX_ADD} at a time.</p>}
        {tooLong && <p className="error" role="alert">Keep each line under 100 characters.</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions">
          <button className="btn primary" type="submit" disabled={busy || !terms.length || tooMany || !!tooLong}>
            {busy ? 'Adding…' : terms.length > 1 ? `Add ${terms.length} words` : 'Add word'}
          </button>
        </div>
      </form>

      {result && (
        <ul className="aw-result" aria-live="polite">
          {result.added.map((a) => (
            <li key={a.text}>
              <button className="linkish" onClick={() => onOpen(a.entry_id)}><span lang="es">{a.headword}</span></button>
              {' '}
              {a.kind === 'PHRASE'
                ? <>added as a phrase{a.words > 0 && <> with its {a.words === 1 ? 'word' : `${a.words} words`}</>}</>
                : a.typed !== a.headword
                  ? <>{a.merged ? 'already here — added the form' : 'added, from'} <span lang="es">{a.typed}</span></>
                  : a.merged ? 'was already in your notebook' : 'added'}
            </li>
          ))}
          {result.skipped.map((s) => (
            <li key={s.text} className="aw-skipped">Skipped “{s.text}”: {s.skipped}</li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** The notebook by word: each with its meaning and the learner's own newest sentence. */
export function WordRows({ q, refresh, covered, onCover, onOpen, onStudy, onAdd }: {
  q: string
  refresh: number
  covered: boolean
  onCover: (covered: boolean) => void
  onOpen: (id: number, form?: string | null) => void
  onStudy: () => void
  onAdd: () => void
}) {
  const [kind, setKind] = useState<Kind | ''>('')
  const [sort, setSort] = useState<Sort>('recent')
  const { page, error, retry, more, loadingMore, hasMore } = usePages<BankSummary, Awaited<ReturnType<typeof api.listBank>>>(
    (range, signal) => api.listBank({ q, kind: kind || undefined, sort, ...range }, signal), `${kind} ${sort} ${q}`,
    { size: PAGE, max: 200, refresh, failed: 'Could not load your words.' })

  const failure = error && <LoadError message={error.message} onRetry={retry} />
  if (failure && !page) return failure
  if (!page) return <p className="status">Loading…</p>
  const { counts } = page
  if (!counts.WORD && !counts.PHRASE)
    return (
      <div className="n-empty">
        <p>Words you log are kept here with their meaning and your sentence. You can also add the ones you already know.</p>
        <div className="actions">
          <button className="btn primary" onClick={onStudy}>Log study</button>
          <button className="btn" onClick={onAdd}>Add words you know</button>
        </div>
      </div>
    )
  return (
    <>
      {!error?.more && failure}
      <div className="n-sort num">
        <label>Show
          <select value={kind} onChange={(e) => setKind(e.target.value as Kind | '')}>
            <option value="">Everything ({counts.WORD + counts.PHRASE})</option>
            <option value="WORD">Words ({counts.WORD})</option>
            <option value="PHRASE">Phrases ({counts.PHRASE})</option>
          </select>
        </label>
        <label>Order
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            <option value="recent">Newest first</option>
            <option value="alpha">A to Z</option>
            <option value="weak">Needs practice first</option>
          </select>
        </label>
        <HideTranslations covered={covered} onCover={onCover} />
      </div>
      {!page.total && <p className="status">{q ? `Nothing matches “${q}”.` : 'Nothing here yet.'}</p>}
      <ul className="n-rows">
        {page.items.map((e) => (
          <li key={e.id} className="n-row">
            <span className="n-row-head">
              {/* Its hit area is the whole row (Notebook.css). Reveal sits on top of it. */}
              <button className={`n-headword${e.strength === 'learning' || e.strength === 'strong' ? ' lit' : ''}`} lang="es"
                onClick={() => onOpen(e.id, e.matched_form)}>{e.headword}</button>
              {e.matched_form && <span className="form-match" title={`${e.matched_form} is a form of ${e.headword}`}>{e.matched_form}</span>}
              {covered && e.translation ? <Covered word={e.headword} meaning={e.translation} />
                : <span className="n-meaning">{e.translation ?? (e.lookup_status === 'pending' ? 'looking up…' : 'no meaning yet')}</span>}
            </span>
            <span className={`n-status ${e.strength}`}>{STRENGTH_LABEL[e.strength]}</span>
            {e.sentence && <span className="n-own" lang="es">{e.sentence}</span>}
          </li>
        ))}
      </ul>
      {error?.more && failure}
      {hasMore && <button className="btn" onClick={more} disabled={loadingMore}>{loadingMore ? 'Loading…' : 'Load more'}</button>}
    </>
  )
}

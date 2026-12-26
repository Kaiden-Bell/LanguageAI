import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { api, ApiError, type BankDetail, type Conjugation, type FormAnalysis } from './api'
import { dayLabel } from './dates'
import { motionReduced } from './motion'
import { STRENGTH_LABEL } from './labels'
import './Word.css'

const FLASH_MS = 1600
const SHOWN = 2

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** "Imperfect subjunctive · yo, él / ella / usted": the persons of one tense together, never a sentence of grammar. */
function reading(analyses: FormAnalysis[]): string {
  const tenses = new Map<string, string[]>()
  for (const a of analyses) tenses.set(a.tense_label, [...(tenses.get(a.tense_label) ?? []), ...(a.person_label ? [a.person_label] : [])])
  return [...tenses].map(([tense, persons]) => capital(tense) + (persons.length ? ` · ${persons.join(', ')}` : '')).join('; ')
}

const MAIN_PERSONS = (key: string) => key !== 'vos' && key !== 'vosotros'

/** Whether a form shows in the main-tenses view (core tenses, without vos and vosotros). */
function inMainView(table: Conjugation, form: string) {
  return table.rows.some((r) => r.core && Object.entries(r.cells).some(([p, fs]) => MAIN_PERSONS(p) && fs.includes(form)))
}

const Irregular = () => <><span className="irr" aria-hidden="true">*</span><span className="sr"> (irregular)</span></>

function ConjugationTable({ table, highlight, flashing }: { table: Conjugation; highlight: string | null; flashing: boolean }) {
  // A searched form that only appears in a rarer tense or person opens the full table.
  const [all, setAll] = useState(() => !!highlight && !inMainView(table, highlight))
  const seen = new Set(table.seen)
  const nonFinite = (forms: string[]) => forms.map((f, i) => (
    <span key={f}>{i > 0 && ', '}<span lang="es">{f}</span>{table.irregular.includes(f) && <Irregular />}</span>
  ))
  const rows = all ? table.rows : table.rows.filter((r) => r.core)
  const persons = all ? table.persons : table.persons.filter((p) => MAIN_PERSONS(p.key))
  const hasIrregular = table.irregular.length > 0 || rows.some((r) => persons.some((p) => r.irregular[p.key]))
  return (
    <>
      <div className="conj-scroll" tabIndex={0} aria-label={`Conjugation of ${table.infinitive}`}>
        <table className="conj" lang="es">
          <thead>
            <tr>
              <th scope="col"><span className="sr">Tense</span></th>
              {persons.map((p) => <th scope="col" key={p.key} title={p.who}>{p.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.tense}>
                <th scope="row" lang="en">
                  {r.label}
                  <span className="conj-when">{r.when}</span>
                </th>
                {persons.map((p) => (
                  <td key={p.key}>
                    {(r.cells[p.key] ?? []).map((f) => {
                      const hl = f === highlight ? { 'data-hl': '', className: flashing ? 'flash' : undefined } : {}
                      const odd = r.irregular[p.key]?.includes(f) && <Irregular />
                      return seen.has(f)
                        ? <mark key={f} title="You have met this form" {...hl}>{f}{odd}</mark>
                        : <span key={f} {...hl}>{f}{odd}</span>
                    })}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button className="linkish small" onClick={() => setAll(!all)}>{all ? 'Main tenses only' : 'All tenses and persons'}</button>
      <p className="foot">
        Gerund {nonFinite(table.gerund)} · past participle {nonFinite(table.participle)}.
        {hasIrregular && ' * Irregular: not what the usual pattern gives.'}
        {seen.size > 0 && ' Highlighted forms are ones you have logged.'}
      </p>
    </>
  )
}

/** What the word means, changed where it is read. */
function Definition({ entry, onSaved }: { entry: BankDetail; onSaved: (e: BankDetail) => void }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const edit = useRef<HTMLButtonElement>(null)

  const waiting = entry.lookup_status === 'pending'
  const asking = !entry.translation && !waiting
  const close = () => {
    flushSync(() => setEditing(false))
    edit.current?.focus()
  }

  async function save(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      onSaved(await api.patchBankEntry(entry.id, { user_translation: text.trim() }))
      setSaving(false)
      close()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save.')
      setSaving(false)
    }
  }

  if (editing || asking)
    return (
      <form className="w-define" onSubmit={save} onKeyDown={(e) => e.key === 'Escape' && !asking && close()}>
        <label htmlFor="w-meaning">What does it mean?</label>
        <div>
          <input id="w-meaning" className="q-write" value={text} maxLength={200} autoComplete="off" autoFocus={editing}
            onChange={(e) => setText(e.target.value)} />
          <button className="btn" type="submit" disabled={saving || text.trim() === (entry.user_translation ?? '')}>{saving ? 'Saving…' : 'Save'}</button>
          {!asking && <button className="btn ghost" type="button" onClick={close}>Cancel</button>}
        </div>
        {editing && entry.user_translation && entry.senses.length > 0 && <p className="w-small">Leave it empty to use the dictionary’s.</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </form>
    )
  return (
    <p className="w-meaning">
      {entry.translation ?? <span className="w-small" role="status">Looking it up…</span>}
      <button ref={edit} className="w-edit" aria-label="Change the meaning" title="Change the meaning" onClick={() => {
        setText(entry.user_translation ?? '')
        setEditing(true)
      }}>
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" aria-hidden="true">
          <path d="M4 20l1-4.5L16.5 4 20 7.5 8.5 19 4 20zM14 6.5l3.5 3.5" />
        </svg>
      </button>
    </p>
  )
}

function Row({ es, note, meaning, onOpen, mark }: {
  es: string
  note?: ReactNode
  meaning?: string | null
  onOpen?: () => void
  /** The form a search was for. */
  mark?: { flashing: boolean }
}) {
  const inside = (
    <>
      <span className="w-es" lang="es">{es}</span>
      {meaning && <span className="w-en">{meaning}</span>}
      {note && <span className="w-small">{note}</span>}
    </>
  )
  return (
    <li {...(mark ? { 'data-hl': '', className: mark.flashing ? 'flash' : undefined } : {})}>
      {onOpen ? <button className="w-row" onClick={onOpen}>{inside}</button> : <div className="w-row">{inside}</div>}
    </li>
  )
}

/** Reference: there when it is wanted, one line when it isn't. */
function Fold({ title, about, open = false, children }: { title: string; about: string; open?: boolean; children: ReactNode }) {
  return (
    <details className="w-fold" open={open}>
      <summary>
        <span><h2>{title}</h2><span className="w-small num">{about}</span></span>
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </summary>
      <div className="w-inside">{children}</div>
    </details>
  )
}

function Sentences({ entry }: { entry: BankDetail }) {
  const [all, setAll] = useState(false)
  const mine = entry.your_sentences
  if (!mine.length) return null
  const lit = entry.strength === 'learning' || entry.strength === 'strong'
  return (
    <section className="w-section">
      <h2>From your life</h2>
      {(all ? mine : mine.slice(0, SHOWN)).map((s, i) => (
        <figure key={i}>
          <p className="n-sentence" lang="es">
            {s.parts.map((p, j) => (p.hit ? <mark key={j} className={lit ? 'lit' : undefined}>{p.text}</mark> : p.text))}
          </p>
          <figcaption className="w-small">{dayLabel(s.created_at)}{s.context_text && ` · ${s.context_text}`}</figcaption>
        </figure>
      ))}
      {!all && mine.length > SHOWN && <button className="linkish small" onClick={() => setAll(true)}>Show all {mine.length} sentences</button>}
    </section>
  )
}

export function WordDetail({ id, highlight, onBack, onOpen }: {
  id: number
  highlight: string | null
  onBack: () => void
  onOpen: (id: number) => void
}) {
  const [entry, setEntry] = useState<BankDetail | null>(null)
  const [flashing, setFlashing] = useState(!!highlight)
  const [confirmRemove, setConfirmRemove] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const page = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    let tries = 0
    let timer: ReturnType<typeof setTimeout>
    const load = () =>
      api
        .getBankEntry(id, controller.signal)
        .then((e) => {
          setEntry(e)
          // The meaning is fetched in the background right after a session is saved; check back briefly.
          if (e.lookup_status === 'pending' && tries++ < 6) timer = setTimeout(load, 1500)
        })
        .catch((err) => {
          if (err.name !== 'AbortError') setError(err instanceof ApiError ? err.message : 'Could not load this word.')
        })
    load()
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [id])

  // Opened from a search for one of its forms: bring that form into view and flash it once.
  const loaded = entry !== null
  useEffect(() => {
    if (!loaded || !highlight) return
    page.current?.querySelector('[data-hl]')?.scrollIntoView({ block: 'center', behavior: motionReduced() ? 'auto' : 'smooth' })
    const timer = setTimeout(() => setFlashing(false), FLASH_MS)
    return () => clearTimeout(timer)
  }, [loaded, highlight])

  async function remove() {
    try {
      await api.removeFromBank(id)
      onBack()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not remove this word.')
    }
  }

  const back = <button className="btn ghost back" onClick={onBack}>← Notebook</button>
  if (error) return <>{back}<p className="error" role="alert">{error}</p></>
  if (!entry) return <>{back}<p className="status">Loading…</p></>

  const answers = entry.stats.hits + entry.stats.partials + entry.stats.misses
  // The dictionary form on its own says nothing the top of the page doesn't.
  const forms = entry.forms.filter((f) => f.form !== entry.headword || (f.meaning && f.meaning !== entry.translation))
  const formShown = forms.some((f) => f.form === highlight)
  const related = [...entry.words, ...entry.phrases]
  const inBreakdown = new Set(entry.breakdown.map((w) => w.entry_id))
  const linked = related.filter((w) => !inBreakdown.has(w.id))
  const senses = entry.senses.flatMap((b) => b.senses)
  return (
    <div className="w-page" ref={page}>
      <div className="w-top">
        {back}
        <span className={`n-status ${entry.strength}`}>{STRENGTH_LABEL[entry.strength]}</span>
      </div>
      <header className="w-head">
        <h1 lang="es">{entry.headword}</h1>
        <p className="w-kind">{entry.kind === 'PHRASE' ? 'phrase' : entry.pos ? entry.pos.toLowerCase() : 'word'}</p>
        <Definition entry={entry} onSaved={setEntry} />
      </header>

      <Sentences entry={entry} />

      {entry.breakdown.length > 0 && (
        <section className="w-section">
          <h2>Word by word</h2>
          <ul className="w-rows">
            {entry.breakdown.map((w, i) => (
              <Row key={i} es={w.surface} meaning={w.translation}
                note={[w.lemma !== w.surface && <span key="l" lang="es">{w.lemma}</span>, reading(w.readings.slice(0, 2))]
                  .filter(Boolean).flatMap((x, j) => (j ? [' · ', x] : [x]))}
                onOpen={w.entry_id ? () => onOpen(w.entry_id!) : undefined} />
            ))}
          </ul>
        </section>
      )}

      {forms.length > 0 && (
        <section className="w-section">
          <h2>{forms.length === 1 ? 'The form you met' : 'Forms you’ve met'}</h2>
          <ul className="w-rows">
            {forms.map((f) => (
              <Row key={f.form} es={f.form} meaning={f.meaning} mark={f.form === highlight ? { flashing } : undefined}
                note={<>
                  {reading(f.analyses)}
                  {f.irregular && ' · irregular'}
                  {f.clitics.length > 0 && <> · with <span lang="es">{f.clitics.join(' + ')}</span></>}
                  {f.also.length > 0 && <> · also a form of <span lang="es">{f.also.join(', ')}</span></>}
                </>} />
            ))}
          </ul>
        </section>
      )}

      {linked.length > 0 && (
        <section className="w-section">
          <h2>{entry.kind === 'PHRASE' ? 'Words in it' : 'Phrases with it'}</h2>
          <ul className="w-rows">
            {linked.map((w) => <Row key={w.id} es={w.headword} meaning={w.translation} onOpen={() => onOpen(w.id)} />)}
          </ul>
        </section>
      )}

      {senses.length > 1 && (
        <Fold title="All meanings" about={`${senses.length} in the dictionary`}>
          {entry.senses.map((block) => (
            <div key={block.pos} className="sense-block">
              <h3 className="sub">{block.pos}</h3>
              <ol className="senses">{block.senses.map((s) => <li key={s.gloss}>{s.gloss}</li>)}</ol>
            </div>
          ))}
        </Fold>
      )}

      {entry.examples.length > 0 && (
        <Fold title="Other examples" about={count(entry.examples.length, 'sentence')}>
          <ul className="examples">
            {entry.examples.map((x) => (
              <li key={x.es}>
                <span lang="es">{x.es}</span>
                <span className="ex-en">{x.en}</span>
              </li>
            ))}
          </ul>
        </Fold>
      )}

      {entry.conjugation && (
        <Fold title="Conjugation" about="Every tense, with the forms you’ve met marked" open={!!highlight && !formShown}>
          <ConjugationTable table={entry.conjugation} highlight={formShown ? null : highlight} flashing={flashing} />
        </Fold>
      )}

      <Fold title="Your history" about={`${entry.sessions_count ? `Logged ${entry.sessions_count === 1 ? 'once' : `${entry.sessions_count} times`}` : 'Added by hand'} · ${answers ? count(answers, 'quiz answer') : 'not asked yet'}`}>
        {answers > 0 && <p>{entry.stats.hits} right, {entry.stats.partials} partly right, {entry.stats.misses} missed.</p>}
        <ul className="w-log">
          {entry.sessions.map((s) => (
            <li key={s.id}>{dayLabel(s.created_at)} <span>{s.context_text || s.activity_type.toLowerCase()}</span></li>
          ))}
          {entry.added_manually && <li>{dayLabel(entry.created_at)} <span>added by hand</span></li>}
        </ul>
        {entry.sessions_count === 0 && (
          <div className="actions">
            {confirmRemove ? (
              <>
                <button className="btn danger-btn" onClick={remove}>Remove {entry.kind === 'PHRASE' ? 'phrase' : 'word'}</button>
                <button className="btn ghost" onClick={() => setConfirmRemove(false)}>Keep it</button>
              </>
            ) : (
              <button className="btn" onClick={() => setConfirmRemove(true)}>Remove from my notebook</button>
            )}
          </div>
        )}
      </Fold>
      {entry.attribution.length > 0 && <p className="foot">{entry.attribution.join(' · ')}</p>}
    </div>
  )
}

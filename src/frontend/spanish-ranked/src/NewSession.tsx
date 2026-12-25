import { useEffect, useRef, useState, type KeyboardEvent, type SubmitEvent } from 'react'
import { flushSync } from 'react-dom'
import { ACTIVITY_TYPES, api, ApiError, type Award } from './api'
import { clearDraft, emptyDraft, keepDraft, MAX_TERMS, newTerm, openDraft, splitPair, type Draft, type DraftTerm } from './draft'
import { PreviewChip } from './TermPreview'
import { useTermPreview } from './useTermPreview'
import './NewSession.css'

const MAX_SENTENCES = 3

const label = (s: string) => s.charAt(0) + s.slice(1).toLowerCase()

type Field = 'term' | 'sentence' | 'minutes'
type Problem = { field: Field; message: string; term?: number }

/** Enter walks down the lines marked data-line; the last one saves. */
const lines = (form: HTMLFormElement | null) => [...(form?.querySelectorAll<HTMLInputElement>('input[data-line]') ?? [])]

function Term({ term, index, open, problem, onChange, onSwap, onRemove }: {
  term: DraftTerm
  index: number
  open: boolean
  problem?: string
  onChange: (t: DraftTerm) => void
  onSwap: (t: DraftTerm) => void
  onRemove: () => void
}) {
  const preview = useTermPreview(open ? term.text : '', term.meaning)
  const n = index ? ` ${index + 1}` : ''
  const english = !!preview?.english_only
  const swap = () => onSwap({ ...term, text: term.meaning, meaning: term.text })
  return (
    <div className="s-term">
      <div className="s-row">
        <input className={`q-write s-big${index || term.text.length > 28 ? ' small' : ''}`} data-line="" data-field={`term${index}`}
          lang="es" value={term.text} maxLength={200} autoComplete="off" autoCapitalize="off" spellCheck={false} enterKeyHint="next"
          aria-label={`Spanish word or phrase${n}`} aria-invalid={!!problem} aria-describedby={problem ? 's-problem' : undefined}
          placeholder={index ? 'otra palabra' : 'te extraño'}
          onChange={(e) => {
            const next = { ...term, text: e.target.value }
            onChange((e.nativeEvent as InputEvent).inputType === 'insertFromPaste' ? splitPair(next) : next)
          }}
          onBlur={() => onChange(splitPair(term))} />
        {index > 0 && <button type="button" className="btn ghost s-remove" onClick={onRemove}>Remove<span className="sr"> word{n}</span></button>}
      </div>
      {problem && <p className="s-problem" id="s-problem" role="alert">{problem}</p>}
      {open && (
        <>
          <label className="s-field">
            <span>What it means <small>optional</small></span>
            <input className="q-write s-line en" data-line="" value={term.meaning} maxLength={200} autoComplete="off" enterKeyHint="next"
              onChange={(e) => onChange({ ...term, meaning: e.target.value })} />
          </label>
          <div className="s-lookup">
            {english ? (
              <p className="s-problem" role="status">
                {term.meaning.trim() ? 'The top line reads as English. ' : 'That reads as English, so it won’t be added to your words. '}
                <button type="button" className="linkish" onClick={swap}>{term.meaning.trim() ? 'Swap the two' : 'Make it the meaning'}</button>
              </p>
            ) : <PreviewChip preview={preview} />}
            {preview?.kind === 'PHRASE' && !english && (
              <label className="term-keep">
                <input type="checkbox" checked={term.keepPhrase} onChange={(e) => onChange({ ...term, keepPhrase: e.target.checked })} />
                Keep as a phrase {term.keepPhrase ? '(and save its words)' : '(save only its words)'}
              </label>
            )}
          </div>
        </>
      )}
    </div>
  )
}

export default function NewSession({ username, firstTerm, onSaved }: { username: string; firstTerm?: string; onSaved: (award: Award) => void }) {
  const [draft, setDraft] = useState(() => openDraft(username, firstTerm))
  const [discarding, setDiscarding] = useState(false)
  const [problem, setProblem] = useState<Problem | null>(null)
  const [errors, setErrors] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const { open, terms, sentences, context, activity, minutes } = draft

  useEffect(() => keepDraft(username, draft), [username, draft])

  const focusEmpty = () => (lines(form.current).find((i) => !i.value.trim()) ?? lines(form.current).at(-1))?.focus()

  useEffect(() => {
    // On a touch screen, focus would throw the keyboard over the page before it has been read.
    if (window.matchMedia('(pointer: fine)').matches) focusEmpty()
  }, [])

  const change = (patch: Partial<Draft>) => {
    setProblem(null)
    setDraft((d) => ({ ...d, ...patch }))
  }
  const setTerm = (i: number, term: DraftTerm) => {
    if (term !== terms[i]) change({ terms: terms.map((t, j) => (i === j ? term : t)) })
  }

  /** Adds something to the form and puts the cursor in the line it brought. */
  function reveal(patch: Partial<Draft>, focus: () => void) {
    flushSync(() => change(patch))
    focus()
  }

  function fail(field: Field, message: string, term?: number) {
    flushSync(() => setProblem({ field, message, term }))
    form.current?.querySelector<HTMLInputElement>(`[data-field="${field}${term ?? ''}"]`)?.focus()
  }

  function onKeyDown(e: KeyboardEvent<HTMLFormElement>) {
    if (e.key !== 'Enter' || e.nativeEvent.isComposing || !open) return
    const all = lines(form.current)
    const next = all[all.indexOf(e.target as HTMLInputElement) + 1]
    if (!all.includes(e.target as HTMLInputElement) || !next) return
    e.preventDefault()
    next.focus()
  }

  async function submit(e: SubmitEvent) {
    e.preventDefault()
    if (busy) return
    const typed = terms.map(splitPair).map((t) => ({ ...t, text: t.text.trim(), meaning: t.meaning.trim() }))
    const said = typed.filter((t) => t.text || t.meaning)
    const unnamed = typed.findIndex((t) => !t.text && t.meaning)
    if (!said.length || unnamed >= 0) return fail('term', 'Type the Spanish here.', Math.max(unnamed, 0))
    if (!open) return reveal({ open: true, terms: said }, focusEmpty)

    const own = sentences.map((s) => s.trim()).filter(Boolean)
    if (!own.length) return fail('sentence', 'Write one sentence with it. It becomes a question for you later.')
    const time = Number(minutes)
    if (!Number.isInteger(time) || time < 1 || time > 1440) return fail('minutes', 'Enter whole minutes, from 1 to 1440.')

    setBusy(true)
    setErrors([])
    try {
      const saved = await api.createSession({
        mode: 'SELF_STUDY',
        activity_type: activity,
        duration_minutes: time,
        context_text: context,
        terms: said.map((t) => t.text),
        meanings: Object.fromEntries(said.filter((t) => t.meaning).map((t) => [t.text, t.meaning])),
        sentences: own,
        words_only: said.filter((t) => !t.keepPhrase).map((t) => t.text),
      })
      clearDraft()
      onSaved(saved.award)
    } catch (err) {
      setErrors(err instanceof ApiError ? err.messages : ['Something went wrong. Your draft is still here.'])
      setBusy(false)
    }
  }

  const problemFor = (field: Field) => (problem?.field === field ? problem.message : undefined)
  const note = (field: Field) => problemFor(field) && <p className="s-problem" id="s-problem" role="alert">{problemFor(field)}</p>
  const flagged = (field: Field) => ({ 'aria-invalid': !!problemFor(field), 'aria-describedby': problemFor(field) ? 's-problem' : undefined })

  return (
    <div className="t-stage s-stage">
      <form className="q-body" ref={form} onSubmit={submit} onKeyDown={onKeyDown} noValidate>
        <h1 className="q-ask lead">What did you pick up?</h1>

        {terms.map((t, i) => (
          <Term key={i} term={t} index={i} open={open} problem={problem?.term === i ? problem.message : undefined}
            onChange={(term) => setTerm(i, term)}
            onSwap={(term) => reveal({ terms: terms.map((old, j) => (i === j ? term : old)) }, focusEmpty)}
            onRemove={() => change({ terms: terms.filter((_, j) => j !== i) })} />
        ))}

        {!open ? (
          <>
            <p className="t-note">A word or a phrase in Spanish.</p>
            <div className="actions"><button className="btn primary" type="submit" disabled={!terms[0].text.trim()}>Continue</button></div>
          </>
        ) : (
          <div className="s-rest">
            {terms.length < MAX_TERMS && !!terms.at(-1)?.text.trim() && (
              <button type="button" className="linkish s-more"
                onClick={() => reveal({ terms: [...terms, newTerm()] }, () => lines(form.current)[terms.length * 2]?.focus())}>
                Add another word
              </button>
            )}

            <div className="s-field">
              <label htmlFor="s-sentence">A sentence of your own with it</label>
              {sentences.map((s, i) => (
                <div className="s-row" key={i}>
                  <input id={i ? undefined : 's-sentence'} className="q-write s-line" data-line="" data-field={i ? undefined : 'sentence'} lang="es"
                    value={s} maxLength={300} autoComplete="off" enterKeyHint="next" aria-label={i ? `Sentence ${i + 1}` : undefined}
                    {...(i ? {} : flagged('sentence'))}
                    onChange={(e) => change({ sentences: sentences.map((old, j) => (i === j ? e.target.value : old)) })} />
                  {i > 0 && (
                    <button type="button" className="btn ghost s-remove" onClick={() => change({ sentences: sentences.filter((_, j) => j !== i) })}>
                      Remove<span className="sr"> sentence {i + 1}</span>
                    </button>
                  )}
                </div>
              ))}
              {note('sentence')}
            </div>
            {sentences.length < MAX_SENTENCES && !!sentences.at(-1)?.trim() && (
              <button type="button" className="linkish s-more"
                onClick={() => reveal({ sentences: [...sentences, ''] }, () => lines(form.current).at(-2)?.focus())}>
                Add another sentence
              </button>
            )}

            <div className="s-field">
              <label htmlFor="s-context">Where did you come across it? <small>optional</small></label>
              <input id="s-context" className="q-write s-line en" data-line="" value={context} maxLength={2000}
                autoComplete="off" enterKeyHint="done" placeholder="On the phone with my mother"
                onChange={(e) => change({ context: e.target.value })} />
            </div>

            <div className="s-box">
              <select aria-label="Activity" value={activity} onChange={(e) => change({ activity: e.target.value })}>
                {ACTIVITY_TYPES.map((a) => <option key={a} value={a}>{label(a)}</option>)}
              </select>
              <label className="num">
                <input data-field="minutes" type="number" inputMode="numeric" min={1} max={1440} value={minutes}
                  aria-label="Minutes" {...flagged('minutes')} onChange={(e) => change({ minutes: e.target.value })} />
                min
              </label>
            </div>
            {note('minutes')}

            {errors.length > 0 && <ul className="error" role="alert">{errors.map((m) => <li key={m}>{m}</li>)}</ul>}

            <div className="actions">
              {discarding ? (
                <>
                  <span>Discard this draft?</span>
                  <button type="button" className="btn" onClick={() => {
                    setDiscarding(false)
                    setErrors([])
                    reveal(emptyDraft(), focusEmpty)
                  }}>Discard</button>
                  <button type="button" className="btn ghost" autoFocus onClick={() => setDiscarding(false)}>Keep it</button>
                </>
              ) : (
                <>
                  <button className="btn primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
                  <button type="button" className="btn ghost" disabled={busy} onClick={() => setDiscarding(true)}>Discard</button>
                </>
              )}
            </div>
          </div>
        )}
      </form>
    </div>
  )
}

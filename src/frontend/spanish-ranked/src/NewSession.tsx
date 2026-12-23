import { useState, type FormEvent } from 'react'
import { ACTIVITY_TYPES, api, ApiError, type Award } from './api'
import { PreviewChip } from './TermPreview'
import { useTermPreview } from './useTermPreview'

const MAX_TERMS = 5
const MAX_SENTENCES = 3

const label = (s: string) => s.charAt(0) + s.slice(1).toLowerCase()

function TermInput({ value, index, keepPhrase, onChange, onKeepPhrase }: {
  value: string
  index: number
  keepPhrase: boolean
  onChange: (v: string) => void
  onKeepPhrase: (keep: boolean) => void
}) {
  const preview = useTermPreview(value)
  const multiword = !!preview && preview.kind === 'PHRASE' && !preview.english_only
  return (
    <div className="term-input">
      <input value={value} maxLength={200} aria-label={`Word or phrase ${index + 1}`} lang="es" autoFocus={index > 0}
        placeholder={index === 0 ? 'te extraño - I miss you' : undefined}
        onChange={(e) => onChange(e.target.value)} />
      <PreviewChip preview={preview} />
      {multiword && (
        <label className="term-keep">
          <input type="checkbox" checked={keepPhrase} onChange={(e) => onKeepPhrase(e.target.checked)} />
          Keep as a phrase {keepPhrase ? '(and save its words)' : '(save only its words)'}
        </label>
      )}
    </div>
  )
}

export default function NewSession({ firstTerm = '', onSaved }: { firstTerm?: string; onSaved: (award: Award) => void }) {
  const [activity, setActivity] = useState('SPEAKING')
  const [minutes, setMinutes] = useState('20')
  const [context, setContext] = useState('')
  const [terms, setTerms] = useState([{ text: firstTerm, keepPhrase: true }])
  const [sentences, setSentences] = useState([''])
  const [errors, setErrors] = useState<string[]>([])
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    const cleanTerms = terms.filter((t) => t.text.trim())
    const cleanSentences = sentences.map((s) => s.trim()).filter(Boolean)
    // The server is the authority; these checks just save a round trip.
    const problems: string[] = []
    if (!cleanTerms.length) problems.push('Enter a word or phrase.')
    if (!cleanSentences.length) problems.push('Write a sentence in Spanish.')
    if (problems.length) return setErrors(problems)

    setBusy(true)
    setErrors([])
    try {
      const saved = await api.createSession({
        mode: 'SELF_STUDY',
        activity_type: activity,
        duration_minutes: Number(minutes),
        context_text: context,
        terms: cleanTerms.map((t) => t.text.trim()),
        sentences: cleanSentences,
        words_only: cleanTerms.filter((t) => !t.keepPhrase).map((t) => t.text.trim()),
      })
      onSaved(saved.award)
    } catch (err) {
      setErrors(err instanceof ApiError ? err.messages : ['Something went wrong.'])
      setBusy(false)
    }
  }

  return (
    <>
      <header className="page-head">
        <h1>Log a study session</h1>
        <p className="lede">One word or phrase and a sentence of your own are enough.</p>
      </header>

      <form className="form" onSubmit={submit}>
        <div className="row2 session-details">
          <label className="field">
            <span>Activity</span>
            <select value={activity} onChange={(e) => setActivity(e.target.value)}>
              {ACTIVITY_TYPES.map((a) => (
                <option key={a} value={a}>{label(a)}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Minutes</span>
            <input type="number" min={1} max={1440} step={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} required />
          </label>
        </div>

        <label className="field">
          <span>What did you talk about or study?</span>
          <textarea value={context} autoFocus={!!firstTerm} onChange={(e) => setContext(e.target.value)} maxLength={2000} rows={2} required
            placeholder="We talked about missing family." />
        </label>

        <fieldset className="group">
          <legend>What words or phrases did you learn?</legend>
          <p className="hint">You can add a meaning after a dash.</p>
          {terms.map((t, i) => (
            <TermInput key={i} index={i} value={t.text} keepPhrase={t.keepPhrase}
              onChange={(text) => setTerms(terms.map((term, j) => i === j ? { ...term, text } : term))}
              onKeepPhrase={(keepPhrase) => setTerms(terms.map((term, j) => i === j ? { ...term, keepPhrase } : term))} />
          ))}
          {terms.length < MAX_TERMS && (
            <button type="button" className="btn ghost" onClick={() => setTerms([...terms, { text: '', keepPhrase: true }])}>
              + Add a word or phrase
            </button>
          )}
        </fieldset>

        <fieldset className="group">
          <legend>How would you use it in another sentence?</legend>
          {sentences.map((s, i) => (
            <input key={i} value={s} maxLength={300} aria-label={`Sentence ${i + 1}`} lang="es" autoFocus={i > 0}
              placeholder={i === 0 ? 'Te extraño mucho, mamá.' : undefined}
              onChange={(e) => setSentences(sentences.map((sentence, j) => i === j ? e.target.value : sentence))} />
          ))}
          {sentences.length < MAX_SENTENCES && (
            <button type="button" className="btn ghost" onClick={() => setSentences([...sentences, ''])}>
              + Add a sentence
            </button>
          )}
        </fieldset>

        {errors.length > 0 && (
          <ul className="error" role="alert">
            {errors.map((m) => <li key={m}>{m}</li>)}
          </ul>
        )}
        <div className="actions">
          <button className="btn primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save session'}</button>
        </div>
      </form>
    </>
  )
}

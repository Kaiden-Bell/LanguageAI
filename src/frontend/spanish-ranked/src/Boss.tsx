import { useEffect, useState } from 'react'
import { api, ApiError, type Assessment, type BossState } from './api'
import { QuizRunner } from './Assessment'
import { useSpanishVoice } from './speech'

const STAGES = [
  ['Listening', 'Hear a word or sentence and pick or type it'],
  ['Reading', 'Understand real Spanish sentences'],
  ['Grammar', 'Who and when, conjugating, word order'],
  ['Writing', 'A short real-life message, graded by the local model'],
]

function pct(x: number) {
  return `${Math.round(x * 100)}%`
}

function time(iso: string) {
  return new Date(iso).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
}

function Outcome({ state, onPractice }: { state: BossState; onPractice: () => void }) {
  const r = state.latest
  if (!r) return null
  const won = r.status === 'PASSED'
  return (
    <section className={`card boss-result ${won ? 'won' : 'lost'}`} aria-live="polite">
      <h2>{won ? `You are now ${r.rank}` : `Not this time`}</h2>
      <p className="meta">
        {won
          ? 'Every stage passed. You have a new rank.'
          : `Each stage needs ${pct(r.stage_pass)} and the whole battle ${pct(r.overall_pass)}. Your missed words are back in your review queue.`}
      </p>
      <ul className="boss-stages">
        {r.stages.map((s) => (
          <li key={s.key} className={s.passed ? 'passed' : 'failed'}>
            <span>{s.label}</span>
            <span className="num">{s.correct}/{s.total} · {pct(s.score)}</span>
            <span>{s.passed ? 'Passed' : 'Not yet'}</span>
          </li>
        ))}
        {r.skipped.map((s) => (
          <li key={s.key} className="skipped">
            <span>{s.label}</span>
            <span>Skipped: {s.reason}</span>
            <span />
          </li>
        ))}
      </ul>
      {!won && r.cooldown_until && (
        <div className="actions">
          <p className="cap">You can try again after {time(r.cooldown_until)}.</p>
          <button className="btn" onClick={onPractice}>Warm up on what you missed</button>
        </div>
      )}
    </section>
  )
}

export default function Boss({ onDone, onPractice, onOpenWord, onThemes }: {
  onDone: () => void
  onPractice: () => void
  onOpenWord: (id: number) => void
  onThemes: () => void
}) {
  const voice = useSpanishVoice()
  const [state, setState] = useState<BossState | null>(null)
  const [quiz, setQuiz] = useState<Assessment | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    api.boss(controller.signal).then(setState).catch((err) => {
      if (err.name !== 'AbortError') setError(err instanceof ApiError ? err.message : 'Could not load the boss battle.')
    })
    return () => controller.abort()
  }, [])

  const graded = quiz?.status === 'GRADED'
  useEffect(() => {
    if (graded) api.boss().then(setState).catch(() => {})
  }, [graded])

  async function begin() {
    setBusy(true)
    setError(null)
    try {
      const r = await api.startBoss(voice.available)
      setState(r.boss)
      setQuiz(r.assessment)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not start the boss battle.')
    }
    setBusy(false)
  }

  if (quiz) {
    return (
      <QuizRunner quiz={quiz} onChange={setQuiz} onDone={onDone} onOpenWord={onOpenWord} onThemes={onThemes} title="Boss battle"
        lead={graded && state && <Outcome state={state} onPractice={onPractice} />} />
    )
  }
  if (!state) return (
    <div className="t-stage">
      <div className="q-body">
        {error ? <p className="error" role="alert">{error}</p> : <p className="t-wait" role="status">Loading…</p>}
      </div>
    </div>
  )

  return (
    <div className="t-stage">
      <div className="q-body">
        <h1 className="q-ask lead">{state.rank ? `Boss battle: ${state.rank}` : 'Boss battle'}</h1>
        <p className="t-note">
          You have the XP for the next rank. Win this to earn it. Each stage tests a different skill, with words from your own notebook.
        </p>
        <ol className="boss-stage-list">
          {STAGES.map(([name, what]) => (
            <li key={name}><strong>{name}</strong><span>{what}</span></li>
          ))}
        </ol>
        <p className="t-note">
          To win, get at least 60% in every stage and 70% overall. If you lose, the words you missed come back in your warm-ups, and you can try again after a short rest.
        </p>
        {voice.checked && !voice.available && <p className="t-note">This browser has no Spanish voice, so the listening stage will be skipped.</p>}
        {state.status === 'COOLDOWN' && state.cooldown_until && <p className="t-note">The boss is resting until {time(state.cooldown_until)}.</p>}
        {state.status === 'NEEDS_WORDS' && <p className="t-note">Log {state.words_needed} more words to unlock this battle.</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions">
          {(state.status === 'READY' || state.status === 'IN_PROGRESS') && (
            <button className="btn primary" onClick={begin} disabled={busy}>
              {busy ? 'Preparing…' : state.status === 'IN_PROGRESS' ? 'Continue the battle' : 'Begin'}
            </button>
          )}
          {state.status === 'COOLDOWN' && <button className="btn primary" onClick={onPractice}>Warm up on what you missed</button>}
          <button className="btn" onClick={onDone}>Back to Today</button>
        </div>
      </div>
    </div>
  )
}

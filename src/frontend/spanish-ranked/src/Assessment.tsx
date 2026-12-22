import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type Assessment as AssessmentData, type AssessmentSummary, type Outcome, type QuizFocus, type QuizPeriodDays } from './api'
import { OUTCOME_LABEL, SKILL_LABEL } from './labels'
import ProgressRecap from './ProgressRecap'
import Question from './Question'
import { recordingSupported } from './recorder'
import { useSpanishVoice } from './speech'
import { SpeechResultView } from './Speaking'

const FOCUS: { value: QuizFocus; label: string; hint: string }[] = [
  { value: 'MIXED', label: 'Mixed', hint: 'Meanings, conjugations, sentences and listening' },
  { value: 'VOCABULARY', label: 'Vocabulary', hint: 'What words mean, both ways' },
  { value: 'GRAMMAR', label: 'Grammar', hint: 'Who and when, conjugating, word order' },
  { value: 'READING', label: 'Reading', hint: 'Understanding real sentences' },
  { value: 'LISTENING', label: 'Listening', hint: 'Hear it, pick it, type it' },
  { value: 'WRITING', label: 'Writing', hint: 'Typed answers and one free sentence' },
  { value: 'SENTENCES', label: 'Sentence practice', hint: 'Write your own sentences; the local model grades them' },
  { value: 'SPEAKING', label: 'Speaking', hint: 'Read real sentences aloud; every sound is scored' },
]

/** Whether speaking questions can be asked here: turned on in Settings, the speech service up, and a
 * browser that can record. */
type SpeakingAvailability = 'off' | 'down' | 'no-mic' | 'ok'

function OutcomePill({ outcome }: { outcome: Outcome }) {
  return <span className={`outcome ${outcome.toLowerCase()}`}>{OUTCOME_LABEL[outcome]}</span>
}

function awardLine(quiz: AssessmentData) {
  const award = quiz.award
  if (!award) return null
  if (award.awarded_xp > 0) return <>+{award.awarded_xp} XP{award.capped && ' (today’s limit reached)'}</>
  if (award.base_xp === 0 && (quiz.correct ?? 0) > 0) {
    return quiz.kind === 'WARMUP' ? 'Only the first warm-up of the day earns XP. It still counts toward your streak.' : 'This repeated a quiz you already took, so it earned no XP.'
  }
  return award.capped ? 'You have reached today’s XP limit for this.' : 'No XP this time.'
}

type RunnerProps = {
  quiz: AssessmentData
  onChange: (q: AssessmentData) => void
  onDone: () => void
  onAgain?: () => void
  onOpenWord?: (entryId: number) => void
  onThemes?: () => void
  title?: string
}

/** Answers one question at a time: code-checked questions show their result straight away. */
export function QuizRunner({ quiz, onChange, onDone, onAgain, onOpenWord, onThemes, title = 'Quiz' }: RunnerProps) {
  const { speak } = useSpanishVoice()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reviewing, setReviewing] = useState<number | null>(null) // item whose feedback is showing
  const nextRef = useRef<HTMLButtonElement>(null)

  const total = quiz.items.length
  const pendingIndex = quiz.items.findIndex((i) => i.response_text === null)
  const shown = reviewing !== null ? quiz.items.find((i) => i.id === reviewing) : null

  useEffect(() => {
    if (shown) nextRef.current?.focus()
  }, [shown])

  // Graded in the background: check back while this screen is open. The app shell also announces it.
  const grading = quiz.status === 'SUBMITTED' && quiz.grading
  useEffect(() => {
    if (!grading) return
    const controller = new AbortController()
    const timer = setInterval(() => {
      api.getAssessment(quiz.id, controller.signal).then((q) => !q.grading && onChange(q)).catch(() => {})
    }, 3000)
    return () => {
      clearInterval(timer)
      controller.abort()
    }
  }, [grading, quiz.id, onChange])

  async function send(call: (itemId: number) => Promise<AssessmentData>, review = true) {
    const item = quiz.items[pendingIndex]
    setBusy(true)
    setError(null)
    try {
      const updated = await call(item.id)
      onChange(updated)
      if (review && (updated.status === 'GENERATED' || item.item_type !== 'WRITE')) setReviewing(item.id)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) onChange(await api.getAssessment(quiz.id).catch(() => quiz))
      // A recording that couldn't be scored (silence, service down) leaves the question open to try again.
      else setError(err instanceof ApiError ? err.message : 'Could not save your answer.')
    }
    setBusy(false)
  }

  const answer = (text: string) => send((id) => api.answerItem(quiz.id, id, text))
  const record = (audio: Blob) => send((id) => api.answerRecording(quiz.id, id, audio))
  const skip = () => send((id) => api.skipSpeaking(quiz.id, id), false)

  async function retry() {
    setBusy(true)
    setError(null)
    try {
      onChange(await api.gradeAssessment(quiz.id))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not grade the quiz.')
    }
    setBusy(false)
  }

  const errorBox = error && <p className="error" role="alert">{error}</p>

  // ---------- feedback for the question just answered ----------
  if (shown) {
    const last = pendingIndex === -1
    return (
      <>
        <header className="page-head">
          <p className="q-progress num">Question {quiz.items.indexOf(shown) + 1} of {total}</p>
        </header>
        <section className={`card q-card q-result ${shown.outcome?.toLowerCase() ?? 'saved'}`} aria-live="polite">
          <p className="q-prompt">{shown.prompt}</p>
          {shown.outcome ? <OutcomePill outcome={shown.outcome} /> : <span className="outcome partial">Saved</span>}
          {shown.payload.input === 'audio' ? (
            <SpeechResultView item={shown} speak={speak} />
          ) : (
            <p className="q-your">You answered: <span lang="es">{shown.response_text}</span></p>
          )}
          {shown.feedback !== 'Correct.' && (
            <p className="quiz-feedback">{shown.feedback ?? 'Your sentence is graded when you finish the quiz.'}</p>
          )}
          <div className="actions">
            <button ref={nextRef} className="btn primary" onClick={() => setReviewing(null)}>
              {last ? 'See results' : 'Next question'}
            </button>
            {shown.entry_id && onOpenWord && shown.outcome && shown.outcome !== 'HIT' && (
              <button className="btn ghost" onClick={() => onOpenWord(shown.entry_id!)}>Open the word</button>
            )}
          </div>
        </section>
      </>
    )
  }

  // ---------- answering ----------
  if (quiz.status === 'GENERATED' && pendingIndex >= 0) {
    const item = quiz.items[pendingIndex]
    return (
      <>
        <header className="page-head">
          <p className="q-progress num">
            {title} · Question {pendingIndex + 1} of {total}
            <span className="q-skill">
              {item.stage ? `${item.stage.charAt(0) + item.stage.slice(1).toLowerCase()} stage` : SKILL_LABEL[item.skill] ?? item.skill}
            </span>
          </p>
          <div className="q-steps" aria-hidden="true">
            {quiz.items.map((i, k) => (
              <span key={i.id} className={`q-step ${i.outcome?.toLowerCase() ?? (i.response_text !== null ? 'saved' : k === pendingIndex ? 'now' : '')}`} />
            ))}
          </div>
        </header>
        <section className="card q-card">
          <Question key={item.id} item={item} busy={busy} speak={speak} onAnswer={answer} onRecord={record} onSkip={skip} />
          {errorBox}
        </section>
      </>
    )
  }

  // ---------- answers saved, the model is grading them in the background ----------
  if (grading) {
    return (
      <>
        <header className="page-head">
          <h1>Grading in the background</h1>
          <p className="lede">
            The local model is reading your {quiz.items.filter((i) => i.item_type === 'WRITE').length === 1 ? 'sentence' : 'sentences'}.
            You can keep using the app; you’ll get a notice when the results are ready.
          </p>
        </header>
        <p className="status grading-wait" role="status"><span className="pulse" aria-hidden="true" />Grading…</p>
        <div className="actions">
          <button className="btn primary" onClick={onDone}>Back to dashboard</button>
          {onAgain && <button className="btn" onClick={onAgain}>Start another quiz</button>}
        </div>
      </>
    )
  }

  // ---------- answers saved, grading failed (the model was down) ----------
  if (quiz.status === 'SUBMITTED') {
    return (
      <>
        <header className="page-head">
          <h1>{busy ? 'Grading your answers…' : 'Grading is pending'}</h1>
          <p className="lede">
            {busy ? 'The local model is reading your sentences.' : 'Your answers are saved. No XP is awarded until the quiz has been graded.'}
          </p>
        </header>
        {!busy && (
          <>
            {quiz.grading_error && <p className="error" role="alert">{quiz.grading_error}</p>}
            <div className="actions">
              <button className="btn primary" onClick={retry}>Try grading again</button>
              <button className="btn ghost" onClick={onDone}>Back to dashboard</button>
            </div>
          </>
        )}
        {errorBox}
      </>
    )
  }

  // ---------- results ----------
  return (
    <>
      <header className="page-head">
        <h1>{quiz.correct} of {total} correct</h1>
        <p className="lede num">{awardLine(quiz)}</p>
      </header>
      {quiz.progress && <ProgressRecap progress={quiz.progress} onThemes={onThemes} />}
      {quiz.grammar_hints_unavailable && (
        <p className="notice" role="status">The grammar checker was unavailable, so your sentences were graded without its hints.</p>
      )}
      <ol className="quiz-list">
        {quiz.items.map((item) => (
          <li className="card quiz-item" key={item.id}>
            <div className="quiz-item-head">
              <span className="cap">{SKILL_LABEL[item.skill] ?? item.skill}</span>
              {item.outcome && <OutcomePill outcome={item.outcome} />}
            </div>
            <p className="quiz-prompt">{item.prompt}</p>
            {item.payload.spanish && <p className="q-spanish small" lang="es">{item.payload.spanish}</p>}
            {item.payload.cloze && (
              <p className="q-spanish small" lang="es">{item.payload.cloze.before}<span className="gap">___</span>{item.payload.cloze.after}</p>
            )}
            {item.payload.input === 'audio' ? (
              <>
                <p className="q-spanish small" lang="es">{item.payload.text}</p>
                <SpeechResultView item={item} speak={speak} />
              </>
            ) : (
              <blockquote className="quiz-answer" lang="es">{item.response_text}</blockquote>
            )}
            {item.feedback && item.feedback !== 'Correct.' && <p className="quiz-feedback">{item.feedback}</p>}
            {item.entry_id && onOpenWord && (
              <button className="linkish small" onClick={() => onOpenWord(item.entry_id!)}>
                Open <span lang="es">{item.concepts[0]}</span> in Words
              </button>
            )}
          </li>
        ))}
      </ol>
      <div className="actions">
        <button className="btn primary" onClick={onDone}>Back to dashboard</button>
        {onAgain && <button className="btn" onClick={onAgain}>Another quiz</button>}
      </div>
    </>
  )
}

type Props = {
  onStudy: () => void
  onDone: () => void
  onOpenWord: (entryId: number) => void
  onThemes: () => void
  /** Open this quiz straight away (from a "graded" notice). */
  initialId?: number | null
}

const KIND_LABEL: Record<AssessmentSummary['kind'], string> = { QUICK: 'Quiz', WARMUP: 'Warm-up', BOSS: 'Boss battle' }

function when(iso: string) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function RecentQuizzes({ onOpen }: { onOpen: (id: number) => void }) {
  const [items, setItems] = useState<AssessmentSummary[] | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    api.listAssessments(0, 8, controller.signal).then((p) => setItems(p.items)).catch(() => {})
    return () => controller.abort()
  }, [])
  if (!items || items.length === 0) return null
  return (
    <section className="recent-quizzes" aria-labelledby="rq">
      <h2 id="rq" className="sub">Recent quizzes</h2>
      <ul className="quiz-history">
        {items.map((q) => (
          <li key={q.id}>
            <button className="bank-row quiz-row" onClick={() => onOpen(q.id)}>
              <span className="bank-head">{KIND_LABEL[q.kind] ?? 'Quiz'}</span>
              <span className="bank-meta">{when(q.created_at)}</span>
              <span className={`strength ${q.status === 'GRADED' ? '' : 'weak'}`}>
                {q.status === 'GRADED' ? `${q.correct} of ${q.total}` : 'Grading or needs a retry'}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function Assessment({ onStudy, onDone, onOpenWord, onThemes, initialId }: Props) {
  const voice = useSpanishVoice()
  const [quiz, setQuiz] = useState<AssessmentData | null>(null)
  const [focus, setFocus] = useState<QuizFocus>('MIXED')
  const [periodDays, setPeriodDays] = useState<QuizPeriodDays>()
  const [loading, setLoading] = useState(!!initialId)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ message: string; needsStudy?: boolean } | null>(null)
  const [speaking, setSpeaking] = useState<SpeakingAvailability>('off')

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([api.settings(controller.signal), api.systemStatus(controller.signal)])
      .then(([prefs, status]) => {
        if (!prefs.speaking) setSpeaking('off')
        else if (!recordingSupported()) setSpeaking('no-mic')
        else setSpeaking(status.speech === 'ok' ? 'ok' : 'down')
      })
      .catch(() => {})
    return () => controller.abort()
  }, [])

  async function open(id: number) {
    setLoading(true)
    try {
      setQuiz(await api.getAssessment(id))
      window.scrollTo({ top: 0 })
    } catch (err) {
      setError({ message: err instanceof ApiError ? err.message : 'Could not open that quiz.' })
    }
    setLoading(false)
  }

  useEffect(() => {
    if (!initialId) return
    const controller = new AbortController()
    api.getAssessment(initialId, controller.signal)
      .then(setQuiz)
      .catch((err) => {
        if (err.name !== 'AbortError') setError({ message: err instanceof ApiError ? err.message : 'Could not open that quiz.' })
      })
      .finally(() => !controller.signal.aborted && setLoading(false))
    return () => controller.abort()
  }, [initialId])

  async function start() {
    setBusy(true)
    setError(null)
    try {
      setQuiz(await api.createAssessment({
        focus, period_days: periodDays, listening: voice.available, speaking: recordingSupported(),
      }))
    } catch (err) {
      setError({
        message: err instanceof ApiError ? err.message : 'Could not create a quiz.',
        needsStudy: err instanceof ApiError && err.status === 409 && err.message.includes('study session'),
      })
    }
    setBusy(false)
  }

  if (loading) return <p className="status">Loading…</p>
  if (quiz) {
    return <QuizRunner quiz={quiz} onChange={setQuiz} onDone={onDone} onOpenWord={onOpenWord} onThemes={onThemes}
      onAgain={() => setQuiz(null)} />
  }

  const offered = FOCUS.filter((f) => f.value !== 'SPEAKING' || speaking === 'ok')
  const chosen = offered.find((f) => f.value === focus) ?? offered[0]
  return (
    <>
      <header className="page-head">
        <h1>Quiz</h1>
        <p className="lede">Practise words from your word bank. Words you miss come back sooner.</p>
      </header>
      <div className="form">
        <div className="row2 quiz-options">
          <div className="field">
            <label htmlFor="quiz-focus">Practise</label>
            <select id="quiz-focus" value={focus} onChange={(e) => setFocus(e.target.value as QuizFocus)} aria-describedby="focus-hint">
              {offered.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
            </select>
            <small className="hint" id="focus-hint">{chosen.hint}{chosen.value === 'MIXED' && speaking === 'ok' ? ', and reading aloud' : ''}.</small>
          </div>
          <div className="field">
            <label htmlFor="quiz-period">Study period</label>
            <select id="quiz-period" value={periodDays ?? ''} aria-describedby="period-hint"
              onChange={(e) => setPeriodDays(e.target.value ? Number(e.target.value) as QuizPeriodDays : undefined)}>
              <option value="">All time</option>
              {[7, 14, 30].map((days) => <option key={days} value={days}>Last {days} days</option>)}
            </select>
            <small className="hint" id="period-hint">
              {periodDays
                ? 'Words you logged in this period come first. Older words fill any gaps.'
                : 'Mix new words with words due for review.'}
            </small>
          </div>
        </div>
        {speaking === 'down' && (
          <p className="hint">Speaking is on, but the speech service isn’t running on the server, so quizzes skip speaking questions for now.</p>
        )}
        {speaking === 'no-mic' && (
          <p className="hint">Speaking is on, but this browser can’t record here (microphones need HTTPS or localhost), so quizzes skip speaking questions.</p>
        )}
        {voice.checked && !voice.available && (
          <p className="hint">This browser has no Spanish voice, so quizzes here skip listening questions.</p>
        )}
        <div className="actions">
          <button className="btn primary" onClick={start} disabled={busy}>{busy ? 'Building your quiz…' : 'Start quiz'}</button>
        </div>
        {error && (
          <div className="error" role="alert">
            <p>{error.message}</p>
            {error.needsStudy && (
              <div className="actions">
                <button className="btn primary" onClick={onStudy}>Start Study Session</button>
              </div>
            )}
          </div>
        )}
      </div>
      <RecentQuizzes onOpen={(id) => open(id)} />
    </>
  )
}

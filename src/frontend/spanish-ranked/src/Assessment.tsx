import { useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, type Assessment as AssessmentData, type AssessmentSummary, type QuizFocus, type QuizPeriodDays } from './api'
import { useDemo } from './demo'
import { smoothly } from './motion'
import Question from './Question'
import QuestionHeader from './QuestionHeader'
import { recordingSupported } from './recorder'
import Results from './Results'
import { useSpanishVoice } from './speech'
import './Assessment.css'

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

/** Why the XP is less than expected, if it is. */
function xpNote(quiz: AssessmentData): string | null {
  const award = quiz.award
  if (!award) return null
  if (award.capped) return 'Daily limit reached'
  if (award.awarded_xp === 0 && award.base_xp === 0 && (quiz.correct ?? 0) > 0) {
    return quiz.kind === 'WARMUP' ? 'Only the day’s first warm-up earns XP' : 'You already earned XP for this quiz'
  }
  return null
}

type RunnerProps = {
  quiz: AssessmentData
  onChange: (q: AssessmentData) => void
  onDone: () => void
  onAgain?: () => void
  onOpenWord?: (entryId: number) => void
  onThemes?: () => void
  title?: string
  /** Shown above the results. */
  lead?: ReactNode
  /** On the home screen: the open question sits in the page, and going on from it takes over the window. */
  home?: { top: ReactNode; line: ReactNode }
}

/** Answers one question at a time: code-checked questions show their result straight away. */
export function QuizRunner({ quiz, onChange, onDone, onAgain, onOpenWord, onThemes, title = 'Quiz', lead, home }: RunnerProps) {
  const { speak, available } = useSpanishVoice()
  const demo = useDemo()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reviewing, setReviewing] = useState<number | null>(null) // item whose feedback is showing
  const [atHome, setAtHome] = useState(!!home)
  const [fresh] = useState(quiz.status !== 'GRADED')

  const total = quiz.items.length
  const pendingIndex = quiz.items.findIndex((i) => i.response_text === null)
  const shown = reviewing !== null ? quiz.items.find((i) => i.id === reviewing) : null

  const current = shown ?? (quiz.status === 'GENERATED' ? quiz.items[pendingIndex] : undefined)

  // The scene sits outside this component, so how lit it is travels as a CSS variable on the root.
  const staged = !!current || quiz.status === 'GRADED'
  const lit = quiz.items.filter((i) => i.response_text !== null).length / total
  useEffect(() => {
    if (!staged) return
    const root = document.documentElement
    root.style.setProperty('--lit', String(lit))
    return () => {
      root.style.removeProperty('--lit')
    }
  }, [staged, lit])

  // Graded in the background: check back while this screen is open. The app shell also announces it.
  const grading = quiz.status === 'SUBMITTED' && quiz.grading
  useEffect(() => {
    if (!grading) return
    const controller = new AbortController()
    const timer = setInterval(() => {
      api.getAssessment(quiz.id, controller.signal).then((q) => !q.grading && smoothly(() => onChange(q))).catch(() => {})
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
      if (review && (updated.status === 'GENERATED' || item.item_type !== 'WRITE')) {
        onChange(updated)
        setReviewing(item.id)
      } else if (updated.status === 'GENERATED') onChange(updated)
      else smoothly(() => onChange(updated))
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

  // ---------- one question, before and after its answer ----------
  if (current) {
    const position = quiz.items.indexOf(current)
    const run = position - quiz.items.slice(0, position + 1).findLastIndex((i) => i.outcome !== 'HIT')
    // Boss battles and warm-ups can be picked up again.
    const losesPlace = quiz.kind === 'QUICK' && lit > 0 && lit < 1
    const next = () => {
      const update = () => {
        setReviewing(null)
        setAtHome(false)
      }
      if (atHome || pendingIndex === -1) smoothly(update)
      else update()
    }
    const question = (
      <Question key={current.id} item={current} answered={!!shown} run={run} last={pendingIndex === -1} busy={busy} error={error}
        speak={speak} onAnswer={answer} onRecord={record} onSkip={skip} onNext={next} calm={atHome}
        note={atHome ? `${position > 0 ? 'Back to today’s warm-up' : 'Today’s warm-up'}, question ${position + 1} of ${total}` : undefined} />
    )
    if (home && atHome) return <div className="t-stage">{home.top}{question}{home.line}</div>
    return (
      <div className={home ? 'q-stage day' : 'q-stage'}>
        <QuestionHeader title={title} items={quiz.items} current={current} answered={!!shown} confirmLeave={losesPlace} onLeave={onDone} />
        {question}
      </div>
    )
  }

  // ---------- answers saved, the model is grading them in the background ----------
  if (grading) {
    return (
      <div className="t-stage">
        <div className="q-body">
          <h1 className="q-ask lead">Grading your {quiz.items.filter((i) => i.item_type === 'WRITE').length === 1 ? 'sentence' : 'sentences'}</h1>
          <p className="t-note">This can take a minute. Go on with something else, and you’ll get a notice when the results are ready.</p>
          <p className="t-note grading-wait" role="status"><span className="pulse" aria-hidden="true" />Reading what you wrote…</p>
          <div className="actions">
            <button className="btn primary" onClick={onDone}>Back to Today</button>
            {onAgain && <button className="btn" onClick={onAgain}>Start another quiz</button>}
          </div>
        </div>
      </div>
    )
  }

  // ---------- answers saved, grading failed (the model was down) ----------
  if (quiz.status === 'SUBMITTED') {
    return (
      <div className="t-stage">
        <div className="q-body">
          <h1 className="q-ask lead">{busy ? 'Grading your answers…' : 'Your answers are saved, but not graded yet'}</h1>
          <p className="t-note">
            {busy ? `${demo ? 'Claude' : 'The local model'} is reading your sentences.` : 'You get the XP once the quiz has been graded.'}
          </p>
          {!busy && (
            <>
              {quiz.grading_error && <p className="error" role="alert">{quiz.grading_error}</p>}
              <div className="actions">
                <button className="btn primary" onClick={retry}>Try grading again</button>
                <button className="btn" onClick={onDone}>Back to Today</button>
              </div>
            </>
          )}
          {error && <p className="error" role="alert">{error}</p>}
        </div>
      </div>
    )
  }

  return (
    <Results quiz={quiz} fresh={fresh} title={title} xpNote={xpNote(quiz)} lead={lead} canListen={available} speak={speak}
      onDone={onDone} onAgain={onAgain} onOpenWord={onOpenWord} onThemes={onThemes} />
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
      <h2 id="rq">Recent quizzes</h2>
      <ul>
        {items.map((q) => (
          <li key={q.id}>
            <button onClick={() => onOpen(q.id)}>
              <span>{KIND_LABEL[q.kind] ?? 'Quiz'}</span>
              <span className="rq-when num">{when(q.created_at)}</span>
              <span className="rq-score num">
                {q.status === 'GRADED' ? `${q.correct} of ${q.total} right` : 'Not graded yet'}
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
  const demo = useDemo()
  const [quiz, setQuiz] = useState<AssessmentData | null>(null)
  const [focus, setFocus] = useState<QuizFocus>('MIXED')
  const [periodDays, setPeriodDays] = useState<QuizPeriodDays>()
  const [loading, setLoading] = useState(!!initialId)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ message: string; needsStudy?: boolean } | null>(null)
  const [speaking, setSpeaking] = useState<SpeakingAvailability>('off')
  const [outage, setOutage] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([api.settings(controller.signal), api.systemStatus(controller.signal)])
      .then(([prefs, status]) => {
        if (demo) setOutage(status.model === 'ok' ? null : 'AI grading isn’t available right now: today’s graded quizzes are used up, or the demo’s budget is spent for now. Quizzes leave out the written sentence.')
        else if (status.model !== 'ok') setOutage('The local language model is not reachable, so quizzes skip free sentences and sentence practice is unavailable.')
        else if (status.languagetool !== 'ok') setOutage('The grammar checker is offline. Free sentences are graded without its hints.')
        if (!prefs.speaking) setSpeaking('off')
        else if (!recordingSupported()) setSpeaking('no-mic')
        else setSpeaking(status.speech === 'ok' ? 'ok' : 'down')
      })
      .catch(() => {})
    return () => controller.abort()
  }, [demo])

  async function open(id: number) {
    setLoading(true)
    try {
      const opened = await api.getAssessment(id)
      smoothly(() => setQuiz(opened))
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
        <p className="lede">Practise words from your notebook. Words you miss come back sooner.</p>
      </header>
      <div className="quiz-setup">
        <div className="row2">
          <div className="field">
            <label htmlFor="quiz-focus">Practise</label>
            <select id="quiz-focus" value={focus} onChange={(e) => setFocus(e.target.value as QuizFocus)} aria-describedby="focus-hint">
              {offered.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
            </select>
            <small className="hint" id="focus-hint">{demo ? chosen.hint.replace('the local model grades', 'Claude grades') : chosen.hint}{chosen.value === 'MIXED' && speaking === 'ok' ? ', and reading aloud' : ''}.</small>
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
        {outage && <p className="hint">{outage}</p>}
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
                <button className="btn primary" onClick={onStudy}>Log study</button>
              </div>
            )}
          </div>
        )}
      </div>
      <RecentQuizzes onOpen={(id) => open(id)} />
    </>
  )
}

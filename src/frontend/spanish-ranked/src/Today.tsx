import { useCallback, useEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react'
import { api, ApiError, type Assessment, type AssessmentItem, type Progress, type Today as TodayData } from './api'
import { sizeFor } from './answers'
import { QuizRunner } from './Assessment'
import { smoothly } from './motion'
import { Landed, SavedCue } from './Question'
import { rankRatio } from './rank'
import { expectVoice, useSpanishVoice } from './speech'
import './Today.css'

type Props = {
  notice?: string
  /** Goes up when something elsewhere changed the rank or streak. */
  refresh: number
  onStudy: (term?: string) => void
  onAgain: () => void
  onProgress: () => void
  onBoss: () => void
  onReview: (quizId: number) => void
  onOpenWord: (entryId: number) => void
  onThemes: () => void
}

/** What the bar is filling towards. */
function goal({ next_rank: next, xp_to_next, boss }: Progress): string {
  if (!next) return 'Highest rank reached'
  if (boss.status === 'NEEDS_WORDS') return `${boss.words_needed} words to the boss`
  if (boss.status === 'COOLDOWN') return 'The boss is resting'
  if (boss.rank) return `Beat the boss for ${next.name}`
  return `${xp_to_next} XP to ${next.name}`
}

/** Rank, streak and the way to the next rank, and the way to log study whatever the page is showing. */
function StatusLine({ progress, onProgress, onBoss, onStudy }: {
  progress: Progress | null
  onProgress: () => void
  onBoss: () => void
  onStudy?: () => void
}) {
  const boss = progress?.boss.status
  const streak = progress?.streak.current
  return (
    <div className="t-line">
      {progress && (
        <button className="t-progress num" onClick={onProgress}>
          <span className="t-rank"><strong>{progress.rank.name}</strong>{!!streak && <span>{streak}-day streak</span>}</span>
          <span className="t-goal">{goal(progress)}</span>
          <span className="bar" aria-hidden="true"><span className="fill" style={{ '--w': rankRatio(progress) } as CSSProperties} /></span>
          <span className="sr">. Open your progress</span>
        </button>
      )}
      <div className="t-line-actions">
        {boss === 'READY' && <button className="btn" onClick={onBoss}>Face the boss</button>}
        {boss === 'IN_PROGRESS' && <button className="btn" onClick={onBoss}>Continue the battle</button>}
        {onStudy && <button className="btn t-log" onClick={onStudy}>Log study</button>}
      </div>
    </div>
  )
}

function Capture({ onStudy }: { onStudy: (term: string) => void }) {
  const [term, setTerm] = useState('')
  function submit(e: FormEvent) {
    e.preventDefault()
    if (term.trim()) onStudy(term.trim())
  }
  return (
    <form className="q-body" onSubmit={submit}>
      <h2 className="q-ask lead" id="t-capture">What Spanish did you pick up?</h2>
      <input className="q-write" lang="es" value={term} maxLength={200} autoFocus={window.matchMedia('(pointer: fine)').matches} autoComplete="off" autoCapitalize="off" spellCheck={false}
        aria-labelledby="t-capture" aria-describedby="t-capture-hint" placeholder="te extraño - I miss you" onChange={(e) => setTerm(e.target.value)} />
      <p className="t-note" id="t-capture-hint">A word or a phrase, with its meaning after a dash. Add a sentence and it becomes a question here.</p>
      <div className="actions">
        <button className="btn primary" type="submit" disabled={!term.trim()}>Continue</button>
      </div>
    </form>
  )
}

/** The sentence worth ending the day on: the learner's own, then one they got right. */
function keepsake(items: AssessmentItem[]) {
  const gaps = items.filter((i) => i.payload.cloze && i.answer)
  const own = gaps.filter((i) => i.payload.saved)
  return own.find((i) => i.outcome === 'HIT') ?? own[0] ?? gaps.find((i) => i.outcome === 'HIT')
}

function Done({ warmup, dueTomorrow, onStudy, onAgain, onReview }: {
  warmup: Assessment
  dueTomorrow: number
  onStudy: () => void
  onAgain: () => void
  onReview: () => void
}) {
  // The place stays lit for the rest of the day.
  useEffect(() => {
    const root = document.documentElement
    root.style.setProperty('--lit', '1')
    return () => {
      root.style.removeProperty('--lit')
    }
  }, [])

  const item = keepsake(warmup.items)
  const cloze = item?.payload.cloze
  return (
    <div className={`q-body t-done${cloze ? ` size-${sizeFor(cloze.before + item.answer + cloze.after)}` : ''}`}>
      {cloze && <p className="q-ask">{item.payload.saved ? <SavedCue saved={item.payload.saved} /> : 'You remembered this today'}</p>}
      {cloze && <p className="q-sentence" lang="es">{cloze.before}<Landed item={item} />{cloze.after}</p>}
      {cloze && item.payload.translation && <p className="q-hints">“{item.payload.translation}”</p>}
      <h2 className={cloze ? 't-done-head' : 'q-ask lead'}>{warmup.correct ? <><span lang="es">¡Muy bien!</span> You’re done for today.</> : 'You’re done for today.'}</h2>
      {dueTomorrow > 0 && (
        <p className="t-note num">{dueTomorrow} {dueTomorrow === 1 ? 'word is' : 'words are'} waiting for you tomorrow.</p>
      )}
      <p className="t-note num">
        <button className="linkish" onClick={onReview}>{warmup.correct} of {warmup.items.length} right</button> today
      </p>
      <div className="actions">
        <button className="btn primary" onClick={onStudy}>Log study</button>
        <button className="btn" onClick={onAgain}>Another round</button>
      </div>
    </div>
  )
}

/** Home. Three layouts: today's first question, a line to save a first word, or the finished day. */
export default function Today({ notice, refresh, onStudy, onAgain, onProgress, onBoss, onReview, onOpenWord, onThemes }: Props) {
  const voice = useSpanishVoice()
  const [today, setToday] = useState<TodayData | null>(null)
  const [visit, setVisit] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [progress, setProgress] = useState<Progress | null>(null)
  const started = useRef(false)

  const listening = voice.checked ? voice.available : expectVoice()
  const load = useCallback((canListen: boolean) => {
    setError(null)
    return api.today(canListen)
      .then((t) => smoothly(() => {
        setToday(t)
        setVisit((v) => v + 1)
      }))
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not open today’s warm-up.'))
  }, [])

  useEffect(() => {
    // The first visit on a device waits to learn whether it has a Spanish voice; later ones remember.
    if (listening === null || started.current) return
    started.current = true
    void load(listening)
  }, [listening, load])

  useEffect(() => {
    const controller = new AbortController()
    api.progress(controller.signal).then(setProgress).catch(() => {})
    return () => controller.abort()
  }, [refresh, visit])

  const reload = () => {
    window.scrollTo({ top: 0 })
    void load(!!listening)
  }
  const line = (withStudy = true) => (
    <StatusLine progress={progress} onProgress={onProgress} onBoss={onBoss} onStudy={withStudy ? () => onStudy() : undefined} />
  )
  const top = (
    <>
      <h1 className="sr">Today</h1>
      {notice && <p className="notice" role="status">{notice}</p>}
    </>
  )
  const page = (body: ReactNode, withStudy = true) => <div className="t-stage">{top}{body}{line(withStudy)}</div>

  if (error && !today)
    return page(
      <div className="q-body">
        <div className="error" role="alert">
          <p>{error}</p>
          <button className="btn" onClick={reload}>Try again</button>
        </div>
      </div>,
    )
  if (!today) return page(<p className="q-body t-wait" role="status">Opening today…</p>)
  if (today.state === 'capture') return page(<Capture onStudy={onStudy} />, false)
  if (today.state === 'done')
    return page(
      <Done warmup={today.warmup} dueTomorrow={today.due_tomorrow} onStudy={() => onStudy()} onAgain={onAgain}
        onReview={() => onReview(today.warmup.id)} />,
      false,
    )
  return (
    <QuizRunner key={visit} quiz={today.warmup} onChange={(warmup) => setToday({ ...today, warmup })} onDone={reload}
      onOpenWord={onOpenWord} onThemes={onThemes} title="Warm-up" home={{ top, line: line() }} />
  )
}

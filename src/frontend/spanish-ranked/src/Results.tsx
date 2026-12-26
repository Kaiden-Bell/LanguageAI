import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import AnswerReview from './AnswerReview'
import type { Assessment, AssessmentItem } from './api'
import { canRetry, forRetry, gradeRetry } from './answers'
import { useDemo } from './demo'
import Embers from './Embers'
import { OUTCOME_LABEL } from './labels'
import { smoothly } from './motion'
import { SkillChanges, XpBox } from './ProgressRecap'
import Question from './Question'
import QuestionHeader, { CloseButton } from './QuestionHeader'
import { headline } from './skillMoves'

type Speak = (text: string, slow?: boolean) => void

/** The missed questions once more. Judged here and never saved: the first answers are the evidence. */
function Retry({ missed, speak, onRight, onClose }: {
  missed: AssessmentItem[]
  speak: Speak
  onRight: (id: number) => void
  onClose: () => void
}) {
  // As they were at the start: each one got right leaves `missed`.
  const [originals] = useState(missed)
  const [items, setItems] = useState(() => originals.map(forRetry))
  const [at, setAt] = useState(0)
  const item = items[at]
  const answered = item.response_text !== null
  const last = at === items.length - 1
  const run = at - items.slice(0, at + 1).findLastIndex((i) => i.outcome !== 'HIT')

  function answer(text: string) {
    const graded = gradeRetry(originals[at], item, text)
    setItems(items.map((i) => (i.id === item.id ? graded : i)))
    if (graded.outcome === 'HIT') onRight(item.id)
  }

  return (
    <div className="q-stage">
      <QuestionHeader title="Second try" items={items} current={item} answered={answered} confirmLeave={false} onLeave={onClose} />
      <Question key={item.id} item={item} answered={answered} run={run} last={last} busy={false} error={null} speak={speak}
        onAnswer={answer} onNext={() => (last ? onClose() : setAt(at + 1))} />
    </div>
  )
}

type Props = {
  quiz: Assessment
  /** Just finished, rather than opened again from the list of recent quizzes. */
  fresh: boolean
  title: string
  xpNote: string | null
  /** A boss battle's verdict. */
  lead?: ReactNode
  canListen: boolean
  speak: Speak
  onDone: () => void
  onAgain?: () => void
  onOpenWord?: (id: number) => void
  onThemes?: () => void
}

export default function Results({ quiz, fresh, title, xpNote, lead, canListen, speak, onDone, onAgain, onOpenWord, onThemes }: Props) {
  const demo = useDemo()
  const [view, setView] = useState<'overview' | 'retry' | number>('overview')
  const [relit, setRelit] = useState<number[]>([])
  // The entrance plays once: coming back from an answer, everything is already in place.
  const [arriving, setArriving] = useState(fresh)
  const [allRight, setAllRight] = useState(fresh && quiz.correct === quiz.items.length)
  const [celebrate, setCelebrate] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (view !== 'overview') return
    window.scrollTo({ top: 0 })
    heading.current?.focus({ preventScroll: true })
    if (!allRight) return
    // After the screen has faded in, or the embers are spent before they can be seen.
    const timer = setTimeout(() => setCelebrate(true), 550)
    return () => clearTimeout(timer)
  }, [view, allRight])

  const missed = quiz.items.filter((i) => canRetry(i, canListen) && !relit.includes(i.id))
  // Some misses can't be asked again here (see canRetry), so the button says how many it covers.
  const stillMissed = quiz.items.filter((i) => i.outcome && i.outcome !== 'HIT' && !relit.includes(i.id)).length

  function go(to: typeof view, finished = false) {
    smoothly(() => {
      setArriving(false)
      setCelebrate(false)
      setAllRight(finished)
      setView(to)
    })
  }
  const reviewItem = (id: number) => go(quiz.items.findIndex((i) => i.id === id))

  if (view === 'retry') {
    return <Retry missed={missed} speak={speak} onRight={(id) => setRelit((r) => [...r, id])}
      onClose={() => go('overview', quiz.items.every((i) => i.outcome === 'HIT' || relit.includes(i.id)))} />
  }

  if (typeof view === 'number') {
    return (
      <AnswerReview items={quiz.items} at={view} progress={quiz.progress} relit={relit} speak={speak} onGo={setView}
        onOverview={() => go('overview')} onOpenWord={onOpenWord}
        retry={missed.length > 0 && (
          <button type="button" className="btn primary" onClick={() => go('retry')}>
            {missed.length < stillMissed ? `Try ${missed.length} of the ${stillMissed} you missed again`
              : missed.length === 1 ? 'Try the missed one again' : `Try the ${missed.length} you missed again`}
          </button>
        )} />
    )
  }

  const rankUp = quiz.progress?.rank_up
  const wrong = quiz.items.some((i) => i.outcome && i.outcome !== 'HIT')
  const summary = relit.length > 0 ? `And ${relit.length} more on a second try.` : quiz.progress && headline(quiz.progress.skills)

  return (
    <div className={`q-stage r-stage${arriving ? ' arriving' : ''}`}>
      {celebrate && <Embers target=".r-score" run={5} />}
      <header className="q-top">
        <CloseButton label={`Close ${title.toLowerCase()} results`} onClick={onDone} />
      </header>

      <div className="r-body">
        {lead}
        {rankUp && (rankUp.theme || !lead) && (
          <div className="rank-up" role="status">
            {!lead && <p><strong>Rank up: {rankUp.rank}.</strong> You won the boss battle.</p>}
            {rankUp.theme && (
              <p>
                New theme unlocked: <strong>{rankUp.theme.label}</strong>.
                {onThemes && <> <button className="linkish small" onClick={onThemes}>Try it in Settings</button></>}
              </p>
            )}
          </div>
        )}
        <div className="r-panel">
          <div className="r-head">
            <div>
              <h1 ref={heading} tabIndex={-1} className="r-score num">
                <span className={celebrate ? 'q-landed hit' : undefined}>{quiz.correct} of {quiz.items.length}</span> correct
              </h1>
              {summary && <p className="r-summary">{summary}</p>}
              <ol className="r-marks num" aria-label="Your answers">
                {quiz.items.map((i, k) => (
                  <li key={i.id} style={{ '--i': k } as CSSProperties}>
                    <button type="button" className={i.outcome?.toLowerCase()} onClick={() => go(k)}
                      aria-label={`Question ${k + 1}: ${i.outcome ? OUTCOME_LABEL[i.outcome] : 'Skipped'}. Open this answer`}>
                      {k + 1}<span aria-hidden="true">{i.outcome === 'HIT' ? '✓' : i.outcome === 'PARTIAL' ? '~' : i.outcome ? '✕' : '–'}</span>
                    </button>
                  </li>
                ))}
              </ol>
            </div>
            {quiz.progress && <XpBox xp={quiz.progress.xp} note={xpNote} />}
          </div>

          {quiz.progress && <SkillChanges progress={quiz.progress} items={quiz.items} onOpen={reviewItem} />}
          {quiz.grammar_hints_unavailable && !demo && (
            <p className="r-note">The grammar checker was unavailable, so your sentences were graded without its hints.</p>
          )}

          <footer className="r-actions">
            <button type="button" className={wrong ? 'btn primary' : 'btn'} onClick={() => go(0)}>Review answers</button>
            <button type="button" className={wrong ? 'btn' : 'btn primary'} onClick={onDone}>Done</button>
            {onAgain && <button type="button" className="btn ghost" onClick={onAgain}>Another quiz</button>}
          </footer>
        </div>
      </div>
    </div>
  )
}

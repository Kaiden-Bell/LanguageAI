import { useEffect, useRef, type ReactNode } from 'react'
import type { AssessmentItem, QuizProgress } from './api'
import { explanation } from './answers'
import { OUTCOME_LABEL } from './labels'
import { PlayIcon, SpeechResultView } from './Speaking'
import { movesOf, signed } from './skillMoves'

type Props = {
  items: AssessmentItem[]
  at: number
  progress: QuizProgress | null
  /** Right on a second try. */
  relit: number[]
  speak: (text: string, slow?: boolean) => void
  onGo: (index: number) => void
  onOverview: () => void
  onOpenWord?: (id: number) => void
  /** Offered on the last question while there is something to retry. */
  retry: ReactNode
}

/** One word with the letters that differ from the other marked, when the two are mostly the same. */
function Marked({ word, other }: { word: string; other: string }) {
  const a = word.toLocaleLowerCase('es')
  const b = other.trim().toLocaleLowerCase('es')
  const shortest = Math.min(a.length, b.length)
  let start = 0
  while (start < shortest && a[start] === b[start]) start++
  let end = 0
  while (end < shortest - start && a.at(-1 - end) === b.at(-1 - end)) end++
  const middle = word.slice(start, word.length - end)
  if (/\s/.test(word) || !middle || start + end < shortest / 2) return <>{word}</>
  return <>{word.slice(0, start)}<mark>{middle}</mark>{word.slice(word.length - end)}</>
}

/** One finished question: what was asked, what the learner said, what was right, and how to keep it. */
export default function AnswerReview({ items, at, progress, relit, speak, onGo, onOverview, onOpenWord, retry }: Props) {
  const item = items[at]
  const p = item.payload
  const heading = useRef<HTMLHeadingElement>(null)
  const last = at === items.length - 1

  useEffect(() => {
    window.scrollTo({ top: 0 })
    heading.current?.focus({ preventScroll: true })
  }, [at])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (e.key === 'ArrowRight' && at < items.length - 1) onGo(at + 1)
      if (e.key === 'ArrowLeft' && at > 0) onGo(at - 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [at, items.length, onGo])

  const free = item.item_type === 'WRITE'
  const spoken = p.input === 'audio'
  const right = item.outcome === 'HIT'
  const answerLang = p.input === 'choice' && p.options_lang !== 'es' ? undefined : 'es'
  const typedWord = p.input === 'text' && !free
  const why = explanation(item)
  const moves = (progress?.skills ?? []).flatMap((s) => {
    const move = movesOf(s, items).find((m) => m.item.id === item.id)
    return move?.change ? [{ label: s.label, change: move.change }] : []
  })

  return (
    <div className="q-stage r-stage">
      <header className="q-top">
        <button type="button" className="r-back" onClick={onOverview}><span aria-hidden="true">←</span> Results</button>
        <nav className="r-steps" aria-label="Questions">
          {items.map((i, k) => (
            <button key={i.id} type="button" className={`q-step ${i.outcome?.toLowerCase() ?? ''}`} onClick={() => onGo(k)}
              aria-label={`Question ${k + 1}: ${i.outcome ? OUTCOME_LABEL[i.outcome] : 'Skipped'}`} aria-current={k === at ? 'step' : undefined} />
          ))}
        </nav>
        <span className="q-count num" aria-hidden="true">{at + 1} of {items.length}</span>
      </header>

      <div className="r-body">
        <div className="r-panel">
          <article className="r-review" key={item.id}>
            <div>
              <h1 ref={heading} tabIndex={-1} className={`r-outcome ${item.outcome?.toLowerCase() ?? ''}`}>
                <span className="sr">Question {at + 1}: </span>
                {item.outcome ? OUTCOME_LABEL[item.outcome] : 'Skipped'}
                {relit.includes(item.id) && <span>, then right on your second try</span>}
              </h1>

              <p className="r-asked">{item.prompt}</p>
              {p.cloze && <p className="r-subject" lang="es">{p.cloze.before}<span className="r-blank"><span className="sr">blank</span></span>{p.cloze.after}</p>}
              {p.spanish && <p className="r-subject" lang="es">{p.spanish}</p>}
              {p.translation && <p className="r-asked">“{p.translation}”</p>}
              {p.tts && !spoken && (
                <div className="q-listen">
                  <button type="button" className="btn" onClick={() => speak(p.tts!)}><PlayIcon /> Play</button>
                  <button type="button" className="btn ghost" onClick={() => speak(p.tts!, true)}>Slowly</button>
                </div>
              )}

              {spoken ? (item.skipped
                ? <p className="r-subject" lang="es">{p.text}</p>
                : <SpeechResultView item={item} speak={speak} />
              ) : (
                <dl className="r-compare">
                  <div className={right ? 'right' : free ? '' : 'wrong'}>
                    <dt>{p.input === 'choice' ? 'You chose' : 'You wrote'}</dt>
                    <dd lang={answerLang}>
                      {typedWord && !right && item.answer ? <Marked word={item.response_text ?? ''} other={item.answer} /> : item.response_text}
                    </dd>
                  </div>
                  {!right && item.answer && (
                    <div className="right">
                      <dt>Correct answer</dt>
                      <dd lang={answerLang}>
                        {typedWord ? <Marked word={item.answer} other={item.response_text ?? ''} /> : item.answer}
                      </dd>
                    </div>
                  )}
                </dl>
              )}
            </div>

            <div className="r-lesson">
              {!right && (item.tip?.missed || item.tip?.remember || why) ? (
                <dl className="r-tip">
                  {(item.tip?.missed || why) && <div><dt>What went wrong</dt><dd>{item.tip?.missed ?? why}</dd></div>}
                  {item.tip?.remember && <div><dt>How to remember it</dt><dd>{item.tip.remember}</dd></div>}
                </dl>
              ) : why && <p className="r-why">{why}</p>}
              {moves.length > 0 && (
                <p className="r-effects num">
                  {moves.map((m) => <span key={m.label}>{m.label} <strong className={m.change > 0 ? 'up' : 'down'}>{signed(m.change)}</strong></span>)}
                </p>
              )}
              {item.entry_id && onOpenWord && (
                <button type="button" className="linkish small" onClick={() => onOpenWord(item.entry_id!)}>
                  Open <span lang="es">{item.concepts[0]}</span> in Words
                </button>
              )}
            </div>
          </article>

          <footer className="r-actions">
            <button type="button" className="btn" disabled={at === 0} onClick={() => onGo(at - 1)}>Previous</button>
            {!last ? <button type="button" className="btn primary" onClick={() => onGo(at + 1)}>Next answer</button>
              : retry || <button type="button" className="btn primary" onClick={onOverview}>Back to results</button>}
            {(!last || retry) && <button type="button" className="btn ghost" onClick={onOverview}>Back to results</button>}
          </footer>
        </div>
      </div>
    </div>
  )
}

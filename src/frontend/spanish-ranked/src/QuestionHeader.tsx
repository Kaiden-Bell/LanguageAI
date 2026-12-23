import { useState } from 'react'
import type { AssessmentItem } from './api'

type Props = {
  title: string
  items: AssessmentItem[]
  current: AssessmentItem
  /** The current question's result is showing. */
  answered: boolean
  /** Ask before closing, because the place would be lost. */
  confirmLeave: boolean
  onLeave: () => void
}

export default function QuestionHeader({ title, items, current, answered, confirmLeave, onLeave }: Props) {
  const [leaving, setLeaving] = useState(false)
  const position = items.findIndex((i) => i.id === current.id)
  return (
    <header className="q-top">
      <h1 className="sr">{title}: question {position + 1} of {items.length}</h1>
      {leaving ? (
        <div className="q-leave" role="group" aria-label="Leave this quiz?">
          <p>Leave now and you’ll start a new set next time.</p>
          <button className="btn" onClick={onLeave}>Leave</button>
          <button className="btn primary" autoFocus onClick={() => setLeaving(false)}>Keep going</button>
        </div>
      ) : (
        <>
          <CloseButton label={`Leave ${title.toLowerCase()}`} onClick={() => (confirmLeave ? setLeaving(true) : onLeave())} />
          <div className="q-steps" aria-hidden="true">
            {items.map((i, k) => (
              <span key={i.id} className={`q-step ${answered && k === position ? 'fresh ' : ''}${i.outcome?.toLowerCase() ?? (i.response_text !== null ? 'saved' : k === position ? 'now' : '')}`} />
            ))}
          </div>
          <span className="q-count num" aria-hidden="true">
            {current.stage && `${current.stage.charAt(0)}${current.stage.slice(1).toLowerCase()} · `}{position + 1} of {items.length}
          </span>
        </>
      )}
    </header>
  )
}

export function CloseButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button className="q-close" aria-label={label} onClick={onClick}>
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
        <path d="M4 4l12 12M16 4L4 16" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
      </svg>
    </button>
  )
}

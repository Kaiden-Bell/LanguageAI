import { useState } from 'react'
import type { View } from './Bar'
import { REPO_URL } from './demo'

const STEPS: { view: View; label: string }[] = [
  { view: 'today', label: 'Answer today’s question' },
  { view: 'quiz', label: 'Write a sentence in a quiz' },
  { view: 'notebook', label: 'Look up a word' },
  { view: 'new', label: 'Log something' },
  { view: 'progress', label: 'See the progress' },
]

/** Says that this is a demo, and what is worth trying. */
export default function DemoStrip({ view, onGo }: { view: View; onGo: (view: View) => void }) {
  const [seen, setSeen] = useState<View[]>([])
  return (
    <aside className="demo-strip" aria-label="Demo">
      <p>
        <strong>Demo with sample data.</strong> Deleted after 2 hours.{' '}
        <a href={REPO_URL} target="_blank" rel="noreferrer">Get the app on GitHub</a>
      </p>
      <ul aria-label="Things to try">
        {STEPS.map((s) => (
          <li key={s.view}>
            <button aria-current={view === s.view ? 'step' : undefined} onClick={() => {
              setSeen((old) => [...old, s.view])
              onGo(s.view)
            }}>
              {seen.includes(s.view) && <span aria-hidden="true">✓ </span>}{s.label}
              {seen.includes(s.view) && <span className="sr"> (opened)</span>}
            </button>
          </li>
        ))}
      </ul>
    </aside>
  )
}

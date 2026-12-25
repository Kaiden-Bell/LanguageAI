import type { ReactNode } from 'react'
import './Bar.css'

export type View = 'today' | 'progress' | 'new' | 'quiz' | 'notebook' | 'warmup' | 'boss' | 'settings'

/** Pages without their own item, and the place they belong to. */
const PARENT: Partial<Record<View, View>> = { progress: 'today', boss: 'today', warmup: 'today' }

const ICONS: Partial<Record<View, ReactNode>> = {
  today: <><circle cx="12" cy="12" r="4" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" /></>,
  quiz: <path d="m4 20 1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19l-4 1ZM14.5 6.5l3 3" />,
  notebook: <path d="M6 3.5h11a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H6ZM9.5 3.5v17M12.5 8h3" />,
  new: <path d="M12 5v14M5 12h14" />,
  settings: <><path d="M4 8h9M17 8h3M4 16h3M11 16h9" /><circle cx="15" cy="8" r="2" /><circle cx="9" cy="16" r="2" /></>,
}

function Item({ view, current, onGo, children, className }: {
  view: View
  current: View
  onGo: (view: View) => void
  children: ReactNode
  className?: string
}) {
  return (
    <button className={className} aria-current={(PARENT[current] ?? current) === view ? 'page' : undefined} onClick={() => onGo(view)}>
      <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"
        strokeLinejoin="round" aria-hidden="true">{ICONS[view]}</svg>
      {children}
    </button>
  )
}

/** Along the top on a computer, along the bottom on a phone. Logging is an action, so it sits apart from the places. */
export default function Bar({ view, grading, onGo }: { view: View; grading: boolean; onGo: (view: View) => void }) {
  const item = { current: view, onGo }
  return (
    <nav className="nav" aria-label="Primary">
      <Item view="today" {...item}>Today</Item>
      <Item view="quiz" {...item}>
        <span>Quiz</span>
        {grading && (
          <span className="nav-badge" title="A quiz is being graded in the background">
            <span className="pulse" aria-hidden="true" /><span className="nav-badge-text">Grading</span>
          </span>
        )}
      </Item>
      <Item view="notebook" {...item}>Notebook</Item>
      <Item view="new" className="nav-log" {...item}>Log</Item>
      <Item view="settings" {...item}>Settings</Item>
    </nav>
  )
}

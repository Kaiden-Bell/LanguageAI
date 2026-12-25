import { useEffect, useRef, useState, type CSSProperties } from 'react'
import type { AssessmentItem, QuizProgress, SkillChange } from './api'
import { OUTCOME_LABEL } from './labels'
import { motionReduced } from './motion'
import SkillChart from './SkillChart'
import { changeOf, movesOf, points, signed } from './skillMoves'

const scored = (s: SkillChange) => s.after.status === 'ASSESSED' && s.after.score !== null
const tone = (change: number | null) => (change === null || change === 0 ? '' : change > 0 ? 'up' : 'down')

function SkillRow({ skill, shown, onShow }: { skill: SkillChange; shown: boolean; onShow: () => void }) {
  const { before, after, label } = skill
  if (!scored(skill)) {
    return (
      <li className="sk pending">
        <span className="sk-name">{label}</span>
        <span className="sk-wait">{after.answers_needed} more {after.answers_needed === 1 ? 'answer' : 'answers'} until a score</span>
      </li>
    )
  }
  const change = changeOf(skill)
  const from = before.status === 'ASSESSED' && before.score !== null ? before.score : 0
  return (
    <li className="sk">
      <button type="button" className="sk-row num" aria-expanded={shown} aria-controls="r-details" onClick={onShow}>
        <span className="sk-name">{label}</span>
        <span className="sk-score">{points(after.score!)}%</span>
        <span className={`sk-change ${tone(change)}`}>{change === null ? 'first score' : change === 0 ? 'same' : signed(change)}</span>
        <span className="sk-bar" aria-hidden="true">
          <span className="sk-fill" style={{ '--w': after.score, '--from': from } as CSSProperties} />
        </span>
      </button>
    </li>
  )
}

function Details({ skill, items, onOpen }: { skill: SkillChange; items: AssessmentItem[]; onOpen: (itemId: number) => void }) {
  const moves = movesOf(skill, items)
  return (
    <div className="r-detail" key={skill.key}>
      <h3>{skill.label}</h3>
      <p className="r-explain">The share of your last 30 answers you got right. Newer answers count more.</p>
      <div className="r-detail-body">
        <SkillChart skill={skill} moves={moves} onOpen={onOpen} />
        <ul className="sk-moves num" aria-label={`Questions that counted toward ${skill.label}`}>
          {moves.map((m) => (
            <li key={m.item.id}>
              <button type="button" onClick={() => onOpen(m.item.id)}>
                <i className={`dot ${m.item.outcome?.toLowerCase()}`} aria-hidden="true" />
                <span>Question {m.number}</span>
                <span>{m.item.outcome && OUTCOME_LABEL[m.item.outcome]}</span>
                {m.change !== null && <strong className={tone(m.change)}>{signed(m.change)}</strong>}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

export function SkillChanges({ progress, items, onOpen }: { progress: QuizProgress; items: AssessmentItem[]; onOpen: (itemId: number) => void }) {
  const rows = progress.skills.filter(scored)
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState(() => [...rows].sort((a, b) => Math.abs(changeOf(b) ?? 0) - Math.abs(changeOf(a) ?? 0))[0]?.key)
  const details = useRef<HTMLDivElement>(null)
  const chosen = rows.find((s) => s.key === key)

  useEffect(() => {
    if (!open) return
    const reduced = motionReduced()
    // Once it has its full height, or there is nothing to scroll to yet.
    const timer = setTimeout(() => details.current?.scrollIntoView({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' }), reduced ? 0 : 380)
    return () => clearTimeout(timer)
  }, [open])

  function show(next: string) {
    setOpen(!open || next !== key)
    setKey(next)
  }

  const groups = [
    { title: 'Skills', skills: progress.skills.filter((s) => s.kind === 'SKILL') },
    { title: 'Topics', skills: progress.skills.filter((s) => s.kind === 'AREA') },
  ].filter((g) => g.skills.length > 0)
  if (groups.length === 0) return null

  return (
    <section className="r-progress" aria-labelledby="r-skills">
      <h2 id="r-skills">Your progress</h2>
      <div className="r-groups">
        {groups.map((g) => (
          <div key={g.title}>
            <h3>{g.title}</h3>
            <ul>
              {g.skills.map((s) => <SkillRow key={s.key} skill={s} shown={open && s.key === key} onShow={() => show(s.key)} />)}
            </ul>
          </div>
        ))}
      </div>
      {chosen && (
        <>
          <button type="button" className="r-toggle" aria-expanded={open} aria-controls="r-details" onClick={() => setOpen(!open)}>
            {open ? 'Hide detailed performance' : 'View detailed performance'}
          </button>
          <div id="r-details" ref={details} className={`r-more${open ? ' open' : ''}`} inert={!open}>
            <div><Details key={chosen.key} skill={chosen} items={items} onOpen={onOpen} /></div>
          </div>
        </>
      )}
    </section>
  )
}

export function XpBox({ xp, note }: { xp: QuizProgress['xp']; note: string | null }) {
  const left = xp.band_max !== null ? xp.band_max - xp.after : null
  return (
    <aside className="r-xp num" aria-label="XP">
      <strong>+{xp.gained} XP</strong>
      {note && <span>{note}</span>}
      <span>
        {left === null ? `${xp.rank}, the highest rank`
          : left > 0 ? `${left} XP to ${xp.next_rank}`
          : `${xp.next_rank} boss battle is open`}
      </span>
    </aside>
  )
}

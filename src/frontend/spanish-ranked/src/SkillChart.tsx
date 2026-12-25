import type { SkillChange } from './api'
import { OUTCOME_LABEL } from './labels'
import { points, type Move } from './skillMoves'

type Props = { skill: SkillChange; moves: Move[]; onOpen: (itemId: number) => void }

/** The score over the last answers: a quiet line up to this quiz, then one point per question in it. */
export default function SkillChart({ skill, moves, onOpen }: Props) {
  const scored = moves.filter((m) => m.to !== null)
  const trail = skill.trail.map(points)
  const all = [...trail, ...scored.map((m) => m.to!)]
  if (scored.length === 0 || all.length < 2) return null

  // The change is the story, so the axis zooms in on it, but never so far that one point looks like a cliff.
  let low = Math.floor((Math.min(...all) - 4) / 10) * 10
  let high = Math.ceil((Math.max(...all) + 4) / 10) * 10
  if (high - low < 30) [low, high] = [low - 10, high + 10]
  if (low < 0) [low, high] = [0, Math.max(high, 30)]
  if (high > 100) [low, high] = [Math.min(low, 70), 100]

  const x = (i: number) => (i / (all.length - 1)) * 100
  const y = (v: number) => 100 - ((v - low) / (high - low)) * 100
  const line = (from: number, to: number) => all.slice(from, to).map((v, i) => `${x(from + i)},${y(v)}`).join(' ')
  const start = Math.max(0, trail.length - 1)
  const ticks = [high, Math.round((high + low) / 2), low]

  return (
    <figure className="sc">
      <div className="sc-plot">
        {ticks.map((t) => <span key={t} className="sc-tick num" style={{ top: `${y(t)}%` }}>{t}%</span>)}
        <div className="sc-area">
          {trail.length > 0 && <span className="sc-now" style={{ left: `${x(start)}%` }} />}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((t) => <line key={t} className="grid" x1="0" x2="100" y1={y(t)} y2={y(t)} />)}
            {trail.length > 1 && <polyline className="past" points={line(0, trail.length)} />}
            <polyline className="quiz" points={line(start, all.length)} />
          </svg>
          {scored.map((m, i) => {
            const at = trail.length + i
            return (
              <button key={m.item.id} type="button" className={`sc-dot ${m.item.outcome?.toLowerCase()}`}
                style={{ left: `${x(at)}%`, top: `${y(m.to!)}%` }} onClick={() => onOpen(m.item.id)}
                aria-label={`Question ${m.number}, ${OUTCOME_LABEL[m.item.outcome!].toLowerCase()}: ${skill.label} ${m.to}%. Open this answer`}>
                <span className={`sc-tip num ${x(at) > 80 ? 'end' : x(at) < 20 ? 'start' : ''}`} aria-hidden="true">
                  <strong>Question {m.number}: {OUTCOME_LABEL[m.item.outcome!].toLowerCase()}</strong>
                  {m.from === null ? `First score: ${m.to}%` : `${m.from}% → ${m.to}%`}
                </span>
              </button>
            )
          })}
        </div>
      </div>
      <figcaption className="sc-axis">
        {trail.length > 1 && x(start) > 22 && <span>Earlier answers</span>}
        <span className="sc-this">This quiz</span>
      </figcaption>
    </figure>
  )
}

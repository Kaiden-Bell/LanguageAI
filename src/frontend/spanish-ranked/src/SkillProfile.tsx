import { useEffect, useState, type CSSProperties } from 'react'
import { api, type Skills, type SkillScore } from './api'

function SkillRow({ s }: { s: SkillScore }) {
  const assessed = s.status === 'ASSESSED' && s.score !== null
  const trend = s.trend === null ? null : s.trend > 0.05 ? 'up' : s.trend < -0.05 ? 'down' : 'steady'
  return (
    <li className="skill">
      <span>{s.label}</span>
      {assessed ? (
        <span className="bar" role="img" aria-label={`${s.label}: ${Math.round(s.score! * 100)}%`}>
          <span className="fill" style={{ '--w': s.score } as CSSProperties} />
        </span>
      ) : (
        <span className="bar empty-track" aria-hidden="true" />
      )}
      <span className="skill-val num">
        {assessed
          ? <>{Math.round(s.score! * 100)}%{trend && trend !== 'steady' && <> · {trend === 'up' ? 'improving' : 'slipping'}</>}</>
          : s.key === 'SPEAKING' || s.answers === 0 ? 'Not yet assessed' : `${s.answers_needed} more answers`}
      </span>
    </li>
  )
}

export default function SkillProfile({ refresh }: { refresh: number }) {
  const [skills, setSkills] = useState<Skills | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    // Advisory: without it the page shows the rest.
    api.skills(controller.signal).then(setSkills).catch(() => {})
    return () => controller.abort()
  }, [refresh])

  if (!skills) return null
  const weakest = skills.areas.flatMap((a) => a.weakest ?? []).slice(0, 4)
  return (
    <section className="card analytics-skills" aria-labelledby="sp">
      <div className="card-head">
        <h2 id="sp">Skill profile</h2>
        <span className="cap">All time</span>
      </div>
      <div className="skill-columns">
        <ul className="skill-list">{skills.skills.map((s) => <SkillRow key={s.key} s={s} />)}</ul>
        <div>
          <ul className="skill-list">{skills.areas.map((s) => <SkillRow key={s.key} s={s} />)}</ul>
          {weakest.length > 0 && (
            <p className="meta weakest">
              Weakest:{' '}
              {weakest.map((w, i) => (
                <span key={w.label}>{i > 0 && ', '}<span lang="es">{w.label}</span> <span className="num">{w.correct}/{w.total}</span></span>
              ))}
            </p>
          )}
        </div>
      </div>
      <p className="foot">Scored only from your own recent answers in each skill, once there are {skills.min_answers}. No CEFR level is guessed.</p>
    </section>
  )
}

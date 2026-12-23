import type { AssessmentItem, SkillChange } from './api'

export const points = (score: number) => Math.round(score * 100)

export type Move = { item: AssessmentItem; number: number; from: number | null; to: number | null; change: number | null }

/** Each answer that counted toward a skill, with the points it moved. The rounded changes add up to the rounded total. */
export function movesOf(skill: SkillChange, items: AssessmentItem[]): Move[] {
  let from = skill.before.status === 'ASSESSED' && skill.before.score !== null ? points(skill.before.score) : null
  return skill.steps.flatMap((s) => {
    const index = items.findIndex((i) => i.id === s.item_id)
    const to = s.score === null ? null : points(s.score)
    const move = { item: items[index], number: index + 1, from, to, change: from === null || to === null ? null : to - from }
    from = to
    return index < 0 ? [] : [move]
  })
}

export const signed = (n: number) => (n === 0 ? 'no change' : `${n > 0 ? '+' : '−'}${Math.abs(n)}`)

/** The whole quiz's effect on one score; null when there was no score before it. */
export function changeOf({ before, after }: SkillChange): number | null {
  if (before.status !== 'ASSESSED' || before.score === null || after.score === null) return null
  return points(after.score) - points(before.score)
}

/** The overview in one sentence. */
export function headline(skills: SkillChange[]): string | null {
  const changes = skills.flatMap((s) => changeOf(s) ?? [])
  if (changes.length === 0) return null
  const best = Math.max(...changes)
  if (best <= 0) return changes.some((c) => c < 0) ? 'No score went up this time. Your answers show why.' : 'Your scores held steady.'
  const names = skills.filter((s) => changeOf(s) === best).map((s) => s.label.toLowerCase())
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0]
  return `Your ${list} improved the most.`
}

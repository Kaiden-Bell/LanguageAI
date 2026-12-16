import type { CSSProperties } from 'react'
import type { Progress } from './api'

function time(iso: string) {
  return new Date(iso).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
}

export default function RankProgress({ progress, onBoss, showRemaining = false }: {
  progress: Progress
  onBoss: () => void
  showRemaining?: boolean
}) {
  const { rank, next_rank: next, boss } = progress
  const span = next ? next.min_xp - rank.min_xp : 1
  // Can be below the rank's threshold after a deleted session took its XP back; the rank itself stays.
  const into = Math.max(0, progress.total_xp - rank.min_xp)
  const ratio = next ? Math.min(1, Math.max(0, into / span)) : 1
  let caption = 'Highest rank reached'
  if (boss.rank) caption = `XP reached for ${boss.rank}`
  else if (next) caption = showRemaining
    ? `${progress.xp_to_next} XP until the ${next.name} boss battle`
    : `${into} / ${span} XP to ${next.name}`

  return (
    <>
      <span
        className="bar"
        role="progressbar"
        aria-label={next ? `Progress to ${next.name}` : 'Highest rank reached'}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(ratio * 100)}
      >
        <span className="fill" style={{ '--w': ratio } as CSSProperties} />
      </span>
      <p className="meta num">{caption}{!showRemaining && ` · ${progress.total_xp} XP total`}</p>
      {boss.rank && (
        <div className="boss-callout">
          <p className="meta">
            {boss.status === 'READY' && `Win the boss battle to become ${boss.rank}.`}
            {boss.status === 'IN_PROGRESS' && 'Your boss battle is waiting for you.'}
            {boss.status === 'COOLDOWN' && boss.cooldown_until && `The boss is resting until ${time(boss.cooldown_until)}. Your missed words are in your warm-up.`}
            {boss.status === 'NEEDS_WORDS' && `Log ${boss.words_needed} more words to unlock the boss battle for ${boss.rank}.`}
          </p>
          {(boss.status === 'READY' || boss.status === 'IN_PROGRESS') && (
            <button className="btn" onClick={onBoss}>{boss.status === 'READY' ? 'Face the boss' : 'Continue the battle'}</button>
          )}
        </div>
      )}
    </>
  )
}

import type { Progress } from './api'

/** How far through the current rank, 0 to 1. */
export function rankRatio({ total_xp, rank, next_rank: next }: Progress): number {
  if (!next) return 1
  // Can be below the rank's threshold after a deleted session took its XP back; the rank itself stays.
  return Math.min(1, Math.max(0, (total_xp - rank.min_xp) / (next.min_xp - rank.min_xp)))
}

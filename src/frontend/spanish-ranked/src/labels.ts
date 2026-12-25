import type { Outcome, Strength } from './api'

export const OUTCOME_LABEL: Record<Outcome, string> = { HIT: 'Correct', PARTIAL: 'Partly right', MISS: 'Missed' }

export const STRENGTH_LABEL: Record<Strength, string> = {
  new: 'Not tested yet',
  weak: 'Needs practice',
  learning: 'Learning',
  strong: 'Strong',
}

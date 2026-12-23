import type { Outcome } from './api'

export const OUTCOME_LABEL: Record<Outcome, string> = { HIT: 'Correct', PARTIAL: 'Partly right', MISS: 'Missed' }

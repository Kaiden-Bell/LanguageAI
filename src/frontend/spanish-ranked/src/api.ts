export type User = { username: string; must_change_password: boolean; csrf_token: string }

export type StudySession = {
  id: number
  language_code: string
  mode: 'SELF_STUDY' | 'GUIDED_STUDY'
  activity_type: string
  duration_minutes: number
  context_text: string
  terms: string[]
  sentences: string[]
  created_at: string
  completed_at: string | null
}

export type Award = { base_xp: number; multiplier: number; awarded_xp: number; capped: boolean }

export type BossStage = { key: string; label: string; score: number; correct: number; total: number; passed: boolean }

export type BossResult = {
  stages: BossStage[]
  overall: number
  skipped: { key: string; label: string; reason: string }[]
  stage_pass: number
  overall_pass: number
}

export type BossState = {
  rank: string | null
  status: 'NONE' | 'READY' | 'IN_PROGRESS' | 'COOLDOWN' | 'NEEDS_WORDS'
  cooldown_until: string | null
  words_needed: number
  attempt_id?: number | null
  assessment_id?: number | null
  latest?: ({ id: number; rank: string; status: 'PASSED' | 'FAILED'; assessment_id: number; cooldown_until: string | null } & BossResult) | null
}

export type Progress = {
  total_xp: number
  rank: { name: string; min_xp: number }
  next_rank: { name: string; min_xp: number } | null
  xp_to_next: number | null
  streak: { current: number; active_today: boolean; next_multiplier: number }
  today: { date: string; study_xp: number; study_xp_cap: number }
  boss: Omit<BossState, 'latest'>
}

export type AnalyticsPeriod = '7d' | '30d' | 'all'
export type AnalyticsPoint = { start: string; xp: number; study_minutes: number }
export type AnalyticsReport = {
  period: AnalyticsPeriod
  summary: { xp: number; study_minutes: number; sessions: number; average_minutes: number | null }
  series: AnalyticsPoint[]
  progress: Progress
  milestones: (Progress['rank'] & { earned: boolean; promoted_on: string | null })[]
}

export type Outcome = 'HIT' | 'PARTIAL' | 'MISS'

export type ItemPayload = {
  input: 'choice' | 'text' | 'order' | 'audio'
  /** Speaking: the sentence to read aloud, and the longest recording accepted. */
  text?: string
  max_seconds?: number
  options?: string[]
  options_lang?: 'es'
  spanish?: string
  tts?: string
  hint?: string | null
  translation?: string | null
  cloze?: { before: string; after: string }
  /** The sentence is one the learner saved: during what, and when. */
  saved?: { session_id: number; context: string; at: string }
  tiles?: string[]
  long?: boolean
}

export type Modality = 'READING' | 'WRITING' | 'LISTENING' | 'SPEAKING'

export type AssessmentItem = {
  id: number
  prompt: string
  concepts: string[]
  response_text: string | null
  feedback: string | null
  evidence: { concept_token: string; outcome: Outcome; issue: string }[]
  item_type: string
  modality: Modality
  skill: string
  stage: string | null
  payload: ItemPayload
  entry_id: number | null
  answer: string | null
  outcome: Outcome | null
  /** A missed answer, once the quiz is finished: why, and how to remember the right one. */
  tip?: { missed: string | null; remember: string | null } | null
  /** Speaking questions, once answered. */
  speech?: SpeechResult | null
  /** A speaking question answered with Skip: not scored. */
  skipped?: boolean
}

export type SpeechPhone = { ipa: string; prob: number; score: number | null }

export type SpeechWord = {
  text: string
  /** 0-1 probability the word was acceptable: what the verdict uses. */
  prob: number
  score: number | null
  omitted: boolean
  /** The word's weakest sounds, IPA. */
  weak: string[]
  phones: SpeechPhone[]
}

export type SpeechResult = {
  transcript: string
  /** Share of the sentence's words heard, in order. */
  accuracy: number
  score: number | null
  target_score: number
  fluency: number | null
  targets: string[]
  words: SpeechWord[]
  timing: {
    onset_ms?: number | null
    speech_ms?: number
    span_ms?: number
    pause_count?: number
    longest_pause_ms?: number
    words_per_min?: number
  }
  duration_ms: number | null
  issues: string[]
}

export type QuizPeriodDays = 7 | 14 | 30
export type QuizFocus = 'MIXED' | 'SENTENCES' | 'READING' | 'LISTENING' | 'WRITING' | 'VOCABULARY' | 'GRAMMAR' | 'SPEAKING'

export type Assessment = {
  id: number
  kind: 'QUICK' | 'WARMUP' | 'BOSS'
  focus: QuizFocus | 'UNIT'
  /** GENERATED = waiting for answers, SUBMITTED = answers saved but not graded yet, GRADED = done. */
  status: 'GENERATED' | 'SUBMITTED' | 'GRADED' | 'FAILED'
  created_at: string
  submitted_at: string | null
  graded_at: string | null
  grading_error: string | null
  grammar_hints_unavailable: boolean
  correct: number | null
  items: AssessmentItem[]
  award: Award | null
  /** SUBMITTED and waiting for (or being graded by) the background worker. */
  grading: boolean
  /** Once graded: what this quiz changed. */
  progress: QuizProgress | null
}

export type SkillSnapshot = { status: 'ASSESSED' | 'NOT_ASSESSED'; score: number | null; answers_needed: number }

export type SkillChange = {
  key: string
  label: string
  kind: 'SKILL' | 'AREA'
  before: SkillSnapshot
  after: SkillSnapshot
  /** The score after each of the last answers before this quiz. */
  trail: number[]
  /** The score after each answer in this quiz that counted; null until there are enough answers for one. */
  steps: { item_id: number; outcome: Outcome; score: number | null }[]
}

export type QuizProgress = {
  xp: {
    before: number
    after: number
    gained: number
    rank: string
    band_min: number
    band_max: number | null
    next_rank: string | null
    boss_ready: boolean
  }
  skills: SkillChange[]
  rank_up: { rank: string; theme: { id: string; label: string } | null } | null
}

export type AssessmentSummary = Pick<Assessment, 'id' | 'kind' | 'status' | 'created_at' | 'graded_at' | 'correct'> & { total: number }

export type GradedNotice = { id: number; kind: Assessment['kind']; correct: number | null; total: number; awarded_xp: number; graded_at: string }

export type Activity = { now: string; grading: number[]; graded: GradedNotice[] }

export type SystemStatus = {
  database: 'ok' | 'degraded' | 'down'
  languagetool: 'ok' | 'degraded' | 'down'
  model: 'ok' | 'degraded' | 'down'
  speech: 'ok' | 'down'
  checked_at: string
}

export type LookupStatus = 'pending' | 'ok' | 'not_found' | 'unavailable' | 'offline'
export type Strength = 'new' | 'weak' | 'learning' | 'strong'

export type BankSummary = {
  id: number
  kind: 'WORD' | 'PHRASE'
  headword: string
  pos: string | null
  translation: string | null
  lookup_status: LookupStatus
  forms_seen: string[]
  strength: Strength
  sessions_count: number
  created_at: string
  last_seen_at: string | null
  due_at: string | null
  added_manually: boolean
  /** The learner's newest sentence with it. Only in lists. */
  sentence?: string | null
  /** With a search: the form inside this entry that matched, when it isn't the headword ("quieres" in querer). */
  matched_form?: string | null
}

/** A piece of a sentence. Pieces with an entry are words the learner keeps; `lit` ones they got right last time. */
export type SentencePart = { text: string; entry_id?: number; lit?: boolean }

export type NotebookEntry = {
  id: number
  created_at: string
  activity_type: string
  duration_minutes: number
  context_text: string
  sentences: SentencePart[][]
  words: { term_id: number; entry_id: number | null; text: string; meaning: string | null; lit: boolean }[]
}

export type FormSentence = { es: string; en: string | null; source: 'YOURS' | 'TATOEBA' | 'WIKTIONARY' }

export type BankAddResult = {
  added: { text: string; entry_id: number; headword: string; kind: 'WORD' | 'PHRASE'; typed: string; merged: boolean; words: number }[]
  skipped: { text: string; skipped: string }[]
}

export type FormAnalysis = {
  tense: string
  tense_label: string
  mood?: string
  person: string | null
  person_label: string | null
  who: string | null
  when: string | null
  summary: string
}

export type ConjugationRow = {
  tense: string
  label: string
  mood: string
  when: string
  core: boolean
  cells: Record<string, string[]>
  irregular: Record<string, string[]>
}

export type Conjugation = {
  infinitive: string
  persons: { key: string; label: string; who: string }[]
  rows: ConjugationRow[]
  gerund: string[]
  participle: string[]
  irregular: string[]
  seen: string[]
}

export type BankDetail = BankSummary & {
  forms: { form: string; meaning: string | null; analyses: FormAnalysis[]; clitics: string[]; also: string[]; irregular: boolean; sentences: FormSentence[] }[]
  breakdown: { surface: string; lemma: string; pos: string | null; entry_id: number | null; translation: string | null; readings: FormAnalysis[] }[]
  senses: { pos: string; senses: { gloss: string }[] }[]
  user_translation: string | null
  note: string | null
  auto_translation: string | null
  conjugation: Conjugation | null
  examples: { es: string; en: string; source: string }[]
  your_sentences: { sentence_text: string; session_id: number; created_at: string; context_text: string; parts: { text: string; hit: boolean }[] }[]
  sessions: { id: number; created_at: string; activity_type: string; context_text: string }[]
  words: BankSummary[]
  phrases: BankSummary[]
  results: { outcome: Outcome; modality: string; created_at: string }[]
  stats: { hits: number; partials: number; misses: number; box: number }
  attribution: string[]
}

export type LookupPreview = {
  kind: 'WORD' | 'PHRASE'
  text: string
  translation: string | null
  words: { surface: string; lemma: string; pos: string | null; translation: string | null; forms: FormAnalysis[] }[]
  meaning: string | null
  english_only: boolean
  english: string[]
}

export type EntryBrief = Pick<BankSummary, 'id' | 'kind' | 'headword' | 'translation' | 'strength'>

/** What the home screen opens on. */
export type Today =
  | { state: 'question'; warmup: Assessment; due_tomorrow: number }
  | { state: 'capture'; warmup: null; due_tomorrow: number }
  | { state: 'done'; warmup: Assessment; due_tomorrow: number }

export type SkillScore = {
  key: string
  label: string
  status: 'ASSESSED' | 'NOT_ASSESSED'
  score: number | null
  answers: number
  answers_needed: number
  trend: number | null
  weakest?: { label: string; correct: number; total: number }[]
}

export type Skills = { skills: SkillScore[]; areas: SkillScore[]; min_answers: number }

export type ApiKey = { id: number; name: string; prefix: string; created_at: string; last_used_at: string | null }

export type UserSettings = {
  quiz_items: number
  warmup_items: number
  listening: boolean
  /** Speaking questions (read aloud): needs a microphone and the speech service. */
  speaking: boolean
  motion: 'system' | 'reduce'
  theme: string
}

export type Theme = { id: string; label: string; rank_name: string; scene: string | null; unlocked: boolean }

export type StudySessionInput = {
  mode: 'SELF_STUDY'
  activity_type: string
  duration_minutes: number
  context_text: string
  terms: string[]
  /** The learner's own meaning for a term, by term. */
  meanings?: Record<string, string>
  sentences: string[]
  words_only?: string[]
}

export const ACTIVITY_TYPES = [
  'READING',
  'LISTENING',
  'WATCHING',
  'WRITING',
  'SPEAKING',
  'FLASHCARDS',
  'CLASS',
  'OTHER',
] as const

export class ApiError extends Error {
  status: number
  messages: string[]
  constructor(status: number, messages: string[]) {
    super(messages[0] ?? `Request failed (${status})`)
    this.status = status
    this.messages = messages
  }
}

let csrfToken = ''
let onSignedOut: () => void = () => {}

export function setCsrfToken(token: string) {
  csrfToken = token
}

/** Called when an authenticated request comes back 401 (expired or revoked session). */
export function setSignedOutHandler(handler: () => void) {
  onSignedOut = handler
}

function describeDetail(detail: unknown, status: number): string[] {
  if (typeof detail === 'string') return [detail]
  if (Array.isArray(detail)) {
    // FastAPI validation errors: { loc: ['body', 'terms'], msg: '...' }
    return detail.map((d: { loc?: unknown[]; msg?: string }) => {
      const field = (d.loc ?? []).filter((p) => p !== 'body').join(' › ')
      return field ? `${field}: ${d.msg}` : String(d.msg)
    })
  }
  return [`Request failed (${status})`]
}

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response
  // FormData (a recording) sets its own multipart Content-Type with the boundary.
  const form = body instanceof FormData
  try {
    res = await fetch(path, {
      method,
      signal,
      credentials: 'same-origin',
      headers: {
        ...(body !== undefined && !form ? { 'Content-Type': 'application/json' } : {}),
        ...(method !== 'GET' ? { 'X-CSRF-Token': csrfToken } : {}),
      },
      body: form ? body : body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err
    throw new ApiError(0, ['Cannot reach the backend.'])
  }
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401 && path !== '/api/auth/login') onSignedOut()
    throw new ApiError(res.status, describeDetail(data?.detail, res.status))
  }
  return data as T
}

/** Fired when a quiz goes off to be graded in the background, so the app shell can watch for it. */
export const QUIZ_GRADING_EVENT = 'quiz-grading'

function announceGrading(quiz: Assessment): Assessment {
  if (quiz.grading) window.dispatchEvent(new CustomEvent(QUIZ_GRADING_EVENT, { detail: { id: quiz.id } }))
  return quiz
}

export const api = {
  me: (signal?: AbortSignal) => request<User>('GET', '/api/auth/me', undefined, signal),
  login: (username: string, password: string) =>
    request<User>('POST', '/api/auth/login', { username, password }),
  /** Works signed out. Says whether this server is the public demo. */
  health: (signal?: AbortSignal) => request<{ demo: boolean }>('GET', '/api/health', undefined, signal),
  aboutDemo: (signal?: AbortSignal) => request<{ turnstile_site_key: string; waitlist_url: string }>('GET', '/api/demo', undefined, signal),
  startDemo: (turnstile_token: string) => request<void>('POST', '/api/demo/start', { turnstile_token }),
  logout: () => request<void>('POST', '/api/auth/logout'),
  changePassword: (current_password: string, new_password: string) =>
    request<User>('POST', '/api/auth/change-password', { current_password, new_password }),
  createSession: (input: StudySessionInput) =>
    request<StudySession & { award: Award }>('POST', '/api/study-sessions', input),
  progress: (signal?: AbortSignal) => request<Progress>('GET', '/api/progress', undefined, signal),
  analytics: (period: AnalyticsPeriod, signal?: AbortSignal) =>
    request<AnalyticsReport>('GET', `/api/progress/analytics?period=${period}`, undefined, signal),
  systemStatus: (signal?: AbortSignal) => request<SystemStatus>('GET', '/api/system/status', undefined, signal),
  settings: (signal?: AbortSignal) => request<UserSettings>('GET', '/api/settings', undefined, signal),
  saveSettings: (patch: Partial<UserSettings>) => request<UserSettings>('PATCH', '/api/settings', patch),
  themes: (signal?: AbortSignal) => request<Theme[]>('GET', '/api/settings/themes', undefined, signal),
  signOutOthers: () => request<{ signed_out: number }>('POST', '/api/settings/sign-out-others'),
  apiKeys: (signal?: AbortSignal) => request<ApiKey[]>('GET', '/api/settings/api-keys', undefined, signal),
  createApiKey: (name: string) => request<ApiKey & { key: string }>('POST', '/api/settings/api-keys', { name }),
  revokeApiKey: (id: number) => request<void>('DELETE', `/api/settings/api-keys/${id}`),
  resetAll: (password: string, confirm: string) =>
    request<{ deleted: { study_sessions: number; words: number; quizzes: number } }>('POST', '/api/settings/reset', { password, confirm }),
  boss: (signal?: AbortSignal) => request<BossState>('GET', '/api/boss', undefined, signal),
  startBoss: (listening: boolean) =>
    request<{ boss: BossState; assessment: Assessment }>('POST', '/api/boss', { listening }),
  today: (listening: boolean) => request<Today>('POST', '/api/today', { listening }),
  skills: (signal?: AbortSignal) => request<Skills>('GET', '/api/progress/skills', undefined, signal),
  createWarmup: (listening: boolean) => request<Assessment>('POST', '/api/warmups', { listening }),
  createAssessment: (body: { focus?: QuizFocus; period_days?: QuizPeriodDays; listening?: boolean; speaking?: boolean } = {}) =>
    request<Assessment>('POST', '/api/assessments', body),
  answerItem: (id: number, item_id: number, text: string) =>
    request<Assessment>('POST', `/api/assessments/${id}/answers`, { item_id, text }).then(announceGrading),
  /** A speaking question: the recording is scored by the speech service (a few seconds). */
  answerRecording: (id: number, item_id: number, audio: Blob) => {
    const form = new FormData()
    const ext = audio.type.includes('mp4') ? 'm4a' : audio.type.includes('ogg') ? 'ogg' : 'webm'
    form.append('audio', audio, `answer.${ext}`)
    return request<Assessment>('POST', `/api/assessments/${id}/items/${item_id}/audio`, form).then(announceGrading)
  },
  skipSpeaking: (id: number, item_id: number) =>
    request<Assessment>('POST', `/api/assessments/${id}/items/${item_id}/skip`).then(announceGrading),
  listAssessments: (offset: number, limit = 20, signal?: AbortSignal) =>
    request<{ total: number; items: AssessmentSummary[] }>(
      'GET',
      `/api/assessments?limit=${limit}&offset=${offset}`,
      undefined,
      signal,
    ),
  getAssessment: (id: number, signal?: AbortSignal) =>
    request<Assessment>('GET', `/api/assessments/${id}`, undefined, signal),
  submitAssessment: (id: number, answers: { item_id: number; text: string }[]) =>
    request<Assessment>('POST', `/api/assessments/${id}/submit`, { answers }).then(announceGrading),
  gradeAssessment: (id: number) => request<Assessment>('POST', `/api/assessments/${id}/grade`).then(announceGrading),
  assessmentActivity: (since: string, signal?: AbortSignal) =>
    request<Activity>('GET', `/api/assessments/activity?since=${encodeURIComponent(since)}`, undefined, signal),
  listBank: (params: { q?: string; kind?: 'WORD' | 'PHRASE'; sort?: 'recent' | 'alpha' | 'weak'; offset?: number; limit?: number }, signal?: AbortSignal) => {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') qs.set(k, String(v))
    return request<{ total: number; items: BankSummary[]; counts: { WORD: number; PHRASE: number } }>('GET', `/api/bank?${qs}`, undefined, signal)
  },
  getBankEntry: (id: number, signal?: AbortSignal) => request<BankDetail>('GET', `/api/bank/${id}`, undefined, signal),
  patchBankEntry: (id: number, body: { user_translation?: string; note?: string }) =>
    request<BankDetail>('PATCH', `/api/bank/${id}`, body),
  addToBank: (terms: string[]) => request<BankAddResult>('POST', '/api/bank', { terms }),
  removeFromBank: (id: number) => request<void>('DELETE', `/api/bank/${id}`),
  lookup: (term: string, meaning: string, signal?: AbortSignal) =>
    request<LookupPreview>('GET', `/api/lookup?${new URLSearchParams({ term, meaning })}`, undefined, signal),
  editSession: (id: number, patch: {
    sentences: string[]
    context_text: string
    terms: { term_id: number; text: string }[]
    meanings: { term_id: number; entry_id: number | null; meaning: string }[]
  }) => request<StudySession>('PATCH', `/api/study-sessions/${id}`, patch),
  deleteSession: (id: number) =>
    request<{ deleted: number; xp_removed: number; entries_removed: number }>('DELETE', `/api/study-sessions/${id}`),
  notebook: ({ q, offset, limit }: { q: string; offset: number; limit: number }, signal?: AbortSignal) =>
    request<{ total: number; items: NotebookEntry[] }>('GET', `/api/notebook?${new URLSearchParams({ q, offset: `${offset}`, limit: `${limit}` })}`, undefined, signal),
}

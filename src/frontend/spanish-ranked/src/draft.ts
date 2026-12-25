/** An unsaved study entry. Kept on this device until it is saved, discarded or signed out of, so looking
 * something up half way through costs nothing. */

export type DraftTerm = { text: string; meaning: string; keepPhrase: boolean }
export type Draft = {
  /** The first line has been entered, so the rest of the form is showing. */
  open: boolean
  terms: DraftTerm[]
  sentences: string[]
  context: string
  activity: string
  minutes: string
}

const KEY = 'languageai.draft'
export const MAX_TERMS = 5
export const newTerm = (text = ''): DraftTerm => splitPair({ text, meaning: '', keepPhrase: true })
export const emptyDraft = (): Draft => ({
  open: false, terms: [newTerm()], sentences: [''], context: '', activity: 'SPEAKING', minutes: '20',
})

// The same labels and separators the server reads in a single line (lexicon/parse.py).
const LABEL = /^\s*(?:phrase|words?|verb|noun|adj(?:ective)?|expression|idiom|slang|term|frase|palabra|verbo|expresi[oó]n)\s*:\s*/i
const PAIR = /^(.+?)(?:\s+[-–—=|→]\s+|\s*[=|→]\s*|\s+[–—]\s*|\s*[–—]\s+|:\s+)(.+)$/

/** "pan - bread" becomes the two fields, always in the order it was written. */
export function splitPair(term: DraftTerm): DraftTerm {
  const text = term.text.replace(LABEL, '')
  const pair = term.meaning.trim() ? null : PAIR.exec(text.trim())
  return pair ? { ...term, text: pair[1].trim(), meaning: pair[2].trim() } : term
}

function blank(d: Draft) {
  return !d.context.trim() && !d.sentences.some((s) => s.trim()) && !d.terms.some((t) => t.text.trim() || t.meaning.trim())
}

// Stands in where storage is blocked: the draft then lasts for this visit.
let memory: string | null = null

function read(username: string): Draft | null {
  let raw = memory
  try {
    raw = localStorage.getItem(KEY) ?? memory
  } catch {
    /* storage is blocked */
  }
  if (!raw) return null
  try {
    const { user, draft } = JSON.parse(raw) as { user: string; draft: Draft }
    return user === username && draft.terms.length && draft.sentences.length ? { ...emptyDraft(), ...draft } : null
  } catch {
    return null
  }
}

/** The draft to open with. A word typed on Today joins what was already there. */
export function openDraft(username: string, firstTerm?: string): Draft {
  const draft = read(username) ?? emptyDraft()
  if (!firstTerm) return draft
  const added = newTerm(firstTerm)
  const terms = draft.terms.filter((t) => t.text.trim() || t.meaning.trim())
  const known = terms.some((t) => t.text.trim().toLowerCase() === added.text.toLowerCase())
  return { ...draft, open: true, terms: known || terms.length === MAX_TERMS ? terms : [...terms, added] }
}

export function keepDraft(username: string, draft: Draft) {
  if (blank(draft)) return clearDraft()
  memory = JSON.stringify({ user: username, draft })
  try {
    localStorage.setItem(KEY, memory)
  } catch {
    /* storage is blocked */
  }
}

export function clearDraft() {
  memory = null
  try {
    localStorage.removeItem(KEY)
  } catch {
    /* storage is blocked */
  }
}

import type { AssessmentItem, Outcome } from './api'

/** The server's feedback without the part the screen already shows. */
export function explanation(item: AssessmentItem): string {
  const text = item.feedback ?? ''
  for (const lead of [`The answer is “${item.answer}”.`, 'Correct.']) {
    if (text.startsWith(lead)) return text.slice(lead.length).trim()
  }
  return text
}

// Mirrors practice/check.py, so a retry is judged like the first try.
const normalize = (s: string) =>
  s.normalize('NFC').toLowerCase().replace(/[¿?¡!.,;:"'«»“”()\-–—…]/g, ' ').split(/\s+/).filter(Boolean).join(' ')
const plain = (s: string) => normalize(s).normalize('NFD').replace(/\p{M}/gu, '')

// Tiles are made of words alone, so "Tengo 3 gatos" is in order as "tengo gatos".
const words = (s: string) => (s.normalize('NFC').toLowerCase().match(/\p{L}+/gu) ?? []).join(' ')

/** Share of the sentence's words that were heard, in order. */
function overlap(given: string, expected: string): number {
  const got = plain(given).split(' ')
  const want = plain(expected).split(' ')
  let row = Array<number>(want.length + 1).fill(0)
  for (const word of got) {
    const next = [0]
    want.forEach((w, k) => next.push(word === w ? row[k] + 1 : Math.max(row[k + 1], next[k])))
    row = next
  }
  return row[want.length] / Math.max(got.length, want.length)
}

/** Free sentences need the model and readings need the speech service, so neither can be retried here. */
export function canRetry(item: AssessmentItem, canListen: boolean): boolean {
  return !!item.answer && !!item.outcome && item.outcome !== 'HIT' && item.item_type !== 'WRITE'
    && item.payload.input !== 'audio' && (canListen || !item.payload.tts)
}

export function forRetry(item: AssessmentItem): AssessmentItem {
  const options = item.payload.options
  return {
    ...item, response_text: null, outcome: null,
    // A new order, so the place of the right answer isn't what gets remembered.
    payload: options && options.length > 2 ? { ...item.payload, options: [...options].sort(() => Math.random() - 0.5) } : item.payload,
  }
}

export function gradeRetry(original: AssessmentItem, asked: AssessmentItem, text: string): AssessmentItem {
  const answer = original.answer ?? ''
  const dictation = original.item_type === 'DICTATION'
  const heard = dictation ? overlap(text, answer) : 0
  let outcome: Outcome = 'MISS'
  const same = original.payload.input === 'order' ? words : normalize
  if (same(text) === same(answer)) outcome = 'HIT'
  else if (dictation) outcome = heard >= 0.999 ? 'HIT' : heard >= 0.6 ? 'PARTIAL' : 'MISS'
  else if (original.payload.input === 'text' && plain(text) === plain(answer)) outcome = 'PARTIAL'
  const feedback = outcome === 'HIT' ? 'Correct.'
    : outcome === 'PARTIAL' && dictation ? `Close: you got ${Math.round(heard * 100)}% of the words.`
    : outcome === 'PARTIAL' ? 'Almost: only the accents are off.'
    : original.outcome === 'MISS' ? original.feedback : `The answer is “${answer}”.`
  return { ...asked, response_text: text, outcome, feedback }
}

/** Short Spanish reads like a poster; long sentences still have to fit a phone. */
export function sizeFor(text: string): string {
  const words = text.trim().split(/\s+/).length
  if (words <= 4 && text.length <= 28) return 'lg'
  return words <= 8 ? 'md' : 'sm'
}

import { useEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react'
import type { AssessmentItem, ItemPayload } from './api'
import { explanation, sizeFor } from './answers'
import Embers from './Embers'
import { OUTCOME_LABEL } from './labels'
import { PlayIcon, SpeakAnswer, SpeechResultView } from './Speaking'

const FORM_ID = 'question-form'
const ACCENTS = ['á', 'é', 'í', 'ó', 'ú', 'ñ', 'ü']

type Props = {
  item: AssessmentItem
  /** Answered: the same screen, with the result in place. */
  answered: boolean
  /** Right answers in a row, this one included. */
  run: number
  last: boolean
  busy: boolean
  error: string | null
  speak: (text: string, slow?: boolean) => void
  onAnswer: (text: string) => void
  /** Speaking questions only. */
  onRecord?: (audio: Blob) => void
  onSkip?: () => void
  onNext: () => void
  /** On the home screen: nothing plays by itself, and no keyboard slides up on a phone. */
  calm?: boolean
  /** Shown beside the button until there is a verdict. */
  note?: ReactNode
}

function Listen({ text, speak, autoplay }: { text: string; speak: Props['speak']; autoplay: boolean }) {
  useEffect(() => {
    if (autoplay) speak(text)
    // Play once when the question appears; the buttons replay it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])
  return (
    <div className="q-listen">
      <button type="button" className="btn" onClick={() => speak(text)}><PlayIcon /> Play</button>
      <button type="button" className="btn ghost" onClick={() => speak(text, true)}>Slowly</button>
    </div>
  )
}

export function Landed({ item }: { item: AssessmentItem }) {
  return <span className={`q-landed ${item.outcome?.toLowerCase() ?? 'saved'}`} lang="es">{item.answer ?? item.response_text}</span>
}

function savedWhen(iso: string): string {
  const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const at = new Date(iso)
  const days = Math.round((midnight(new Date()) - midnight(at)) / 86_400_000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 7) return `on ${at.toLocaleDateString('en', { weekday: 'long' })}`
  return `on ${at.toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: days > 300 ? 'numeric' : undefined })}`
}

export function SavedCue({ saved }: { saved: NonNullable<ItemPayload['saved']> }) {
  return <span className="q-saved">You saved this {savedWhen(saved.at)}{saved.context && `\u00a0· ${saved.context}`}</span>
}

function Choices({ item, answered, busy, onAnswer }: Pick<Props, 'item' | 'answered' | 'busy' | 'onAnswer'>) {
  const options = item.payload.options ?? []
  const locked = answered || busy

  useEffect(() => {
    if (locked) return
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return
      const option = options[Number(e.key) - 1]
      if (option) onAnswer(option)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  return (
    <div className="q-options" role="group" aria-label="Choices">
      {options.map((o, i) => {
        const right = answered && o === item.answer
        const wrong = answered && !right && o === item.response_text
        return (
          <button key={o} type="button" className={`q-option${right ? ' right' : wrong ? ' wrong' : ''}`} disabled={locked}
            onClick={() => onAnswer(o)}>
            <span className="q-key num" aria-hidden="true">{i + 1}</span>
            <span lang={item.payload.options_lang}
              className={right && item.outcome === 'HIT' && item.payload.options_lang === 'es' ? 'q-landed hit' : undefined}>{o}</span>
            {right && <span className="sr">(correct answer)</span>}
            {wrong && <span className="sr">(your answer)</span>}
          </button>
        )
      })}
    </div>
  )
}

export default function Question({ item, answered, run, last, busy, error, speak, onAnswer, onRecord, onSkip, onNext, calm = false, note }: Props) {
  const p = item.payload
  const tiles = p.tiles ?? []
  const [value, setValue] = useState('')
  const [picked, setPicked] = useState<number[]>([])
  const field = useRef<HTMLInputElement & HTMLTextAreaElement>(null)
  const next = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (answered) next.current?.focus()
    else if (!calm || window.matchMedia('(pointer: fine)').matches) field.current?.focus()
  }, [answered, calm])

  const typed = p.input === 'text'
  const ordering = p.input === 'order'
  const ready = typed ? !!value.trim() : picked.length === tiles.length

  function submit(e: FormEvent) {
    e.preventDefault()
    if (busy || answered || !ready) return
    onAnswer(typed ? value.trim() : picked.map((i) => tiles[i]).join(' '))
  }

  function insert(ch: string) {
    const el = field.current
    if (!el) return
    const start = el.selectionStart ?? value.length
    setValue(value.slice(0, start) + ch + value.slice(el.selectionEnd ?? start))
    requestAnimationFrame(() => {
      el.focus()
      el.setSelectionRange(start + 1, start + 1)
    })
  }

  const inputProps = {
    ref: field, lang: 'es', value, maxLength: 300, disabled: busy, autoComplete: 'off', autoCapitalize: 'off', spellCheck: false,
    onChange: (e: { target: { value: string } }) => setValue(e.target.value),
  }

  let sentence: ReactNode = null
  let sizing = item.prompt
  if (p.cloze) {
    sizing = `${p.cloze.before} ____ ${p.cloze.after}`
    sentence = (
      <p className="q-sentence" lang="es">
        {p.cloze.before}
        {answered
          ? <Landed item={item} />
          : <input {...inputProps} className="q-gap" aria-label="The missing word" style={{ '--ch': Math.max(5, value.length + 1) } as CSSProperties} />}
        {p.cloze.after}
      </p>
    )
  } else if (p.spanish) {
    sizing = p.spanish
    sentence = <p className="q-sentence" lang="es"><span className={answered && item.outcome === 'HIT' ? 'q-landed hit' : undefined}>{p.spanish}</span></p>
  } else if (ordering) {
    sizing = tiles.join(' ')
    sentence = answered ? (
      <p className="q-sentence q-line"><Landed item={item} /></p>
    ) : (
      <p className="q-sentence q-line" lang="es" aria-label="Your sentence" aria-live="polite">
        {picked.length === 0 && <span className="q-placeholder" lang="en">Tap the words in order</span>}
        {picked.map((i) => (
          <button type="button" key={i} className="q-placed" disabled={busy} aria-label={`Remove ${tiles[i]}`}
            onClick={() => setPicked(picked.filter((x) => x !== i))}>{tiles[i]}</button>
        ))}
      </p>
    )
  } else if (p.input === 'audio') {
    sizing = p.text ?? ''
  }

  // Without a Spanish line of its own, the question is the biggest thing on the screen.
  const promptLeads = !sentence && p.input !== 'audio' && !p.tts
  const showMistake = answered && (typed || ordering) && !!item.outcome && item.outcome !== 'HIT'

  return (
    <>
      {answered && item.outcome === 'HIT' && <Embers target=".q-landed, .speech-words" run={run} />}
      <form id={FORM_ID} className={`q-body size-${sizeFor(sizing)}`} onSubmit={submit}>
        <h2 className={promptLeads ? 'q-ask lead' : 'q-ask'}>
          {p.saved ? <><span className="sr">{item.prompt} </span><SavedCue saved={p.saved} /></> : item.prompt}
        </h2>
        {p.tts && p.input !== 'audio' && <Listen text={p.tts} speak={speak} autoplay={!answered && !calm} />}
        {sentence}
        {(p.hint || (p.translation && p.input !== 'choice')) && (
          <p className="q-hints">
            {p.translation && <span>“{p.translation}”</span>}
            {p.hint && p.hint !== p.translation && (
              <span lang={p.cloze && /^[a-zñáéíóúü]+$/i.test(p.hint) ? 'es' : undefined}>{p.hint}</span>
            )}
          </p>
        )}

        {p.input === 'choice' && <Choices item={item} answered={answered} busy={busy} onAnswer={onAnswer} />}

        {typed && !p.cloze && (answered
          ? <p className={`q-write${p.long ? ' long' : ''}`}><Landed item={item} /></p>
          : p.long
            ? <textarea {...inputProps} className="q-write long" rows={2} aria-label="Your sentence" />
            : <input {...inputProps} className="q-write" aria-label="Your answer" />)}

        {(typed || ordering) && (
          <div className="q-tools">
            {showMistake && <p className="q-mistake">You wrote <s lang="es">{item.response_text}</s></p>}
            {!answered && typed && (
              <div className="accent-bar" role="group" aria-label="Insert a special character">
                {[...ACCENTS, ...(p.long ? ['¿', '¡'] : [])].map((ch) => (
                  <button type="button" key={ch} onClick={() => insert(ch)} disabled={busy} aria-label={`Insert ${ch}`}>{ch}</button>
                ))}
              </div>
            )}
            {!answered && ordering && (
              <div className="tiles" lang="es">
                {tiles.map((t, i) => (
                  <button type="button" key={i} className={`tile${picked.includes(i) ? ' used' : ''}`}
                    disabled={busy || picked.includes(i)} onClick={() => setPicked([...picked, i])}>{t}</button>
                ))}
              </div>
            )}
          </div>
        )}

        {p.input === 'audio' && (answered
          ? <SpeechResultView item={item} speak={speak} />
          : onRecord && onSkip && <SpeakAnswer item={item} busy={busy} speak={speak} onRecord={onRecord} onSkip={onSkip} />)}
      </form>

      <footer className="q-foot">
        <div className="q-verdict" role="status">
          {!answered && note && <span>{note}</span>}
          {answered && (
            <>
              <strong className={item.outcome?.toLowerCase() ?? 'saved'}>{item.outcome ? OUTCOME_LABEL[item.outcome] : 'Saved'}</strong>
              {item.outcome && item.outcome !== 'HIT' && <span className="sr">The answer is {item.answer}.</span>}
              <span>{item.outcome ? explanation(item) : 'Your sentence is graded when you finish.'}</span>
            </>
          )}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {answered ? (
          <button key="next" ref={next} type="button" className="btn primary" onClick={onNext}>{last ? 'See results' : 'Next'}</button>
        ) : (typed || ordering) && (
          <button key="check" type="submit" form={FORM_ID} className="btn primary" disabled={busy || !ready}>{busy ? 'Checking…' : 'Check'}</button>
        )}
      </footer>
    </>
  )
}

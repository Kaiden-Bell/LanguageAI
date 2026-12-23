import { useState } from 'react'
import type { AssessmentItem, SpeechResult, SpeechWord } from './api'
import { useRecorder } from './recorder'

/** Pronunciada's own bands: a word or sound at 80 % or more is good, 50 % or more is close. */
function band(prob: number): 'good' | 'close' | 'weak' {
  return prob >= 0.8 ? 'good' : prob >= 0.5 ? 'close' : 'weak'
}

export function PlayIcon() {
  return (
    <svg className="play-icon" width="11" height="13" viewBox="0 0 12 14" aria-hidden="true"><path d="M1 1.2v11.6L11 7z" fill="currentColor" /></svg>
  )
}

const BAND_LABEL = { good: 'clear', close: 'close', weak: 'try again' }

function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

type AnswerProps = {
  item: AssessmentItem
  busy: boolean
  speak: (text: string, slow?: boolean) => void
  onRecord: (audio: Blob) => void
  onSkip: () => void
}

/** Read the sentence aloud: Record, read, Stop. The recording is scored as soon as it stops. */
export function SpeakAnswer({ item, busy, speak, onRecord, onSkip }: AnswerProps) {
  const p = item.payload
  const max = p.max_seconds ?? 15
  const rec = useRecorder(onRecord, max)
  const recording = rec.state === 'recording'

  return (
    <div className="q-form speak">
      <p className="q-spanish" lang="es">{p.text}</p>
      {p.tts && (
        <div className="q-listen">
          <button type="button" className="btn ghost" onClick={() => speak(p.tts!)} disabled={recording || busy}><PlayIcon /> Hear it</button>
          <button type="button" className="btn ghost" onClick={() => speak(p.tts!, true)} disabled={recording || busy}>Slowly</button>
        </div>
      )}

      {rec.state === 'unsupported' && (
        <p className="notice" role="status">
          This browser can’t record here. Microphones work only over HTTPS, or when the app is opened on this computer
          (localhost).
        </p>
      )}
      {rec.state === 'denied' && (
        <p className="error" role="alert">Microphone access is blocked. Allow it in the browser’s site settings, then press Record again.</p>
      )}
      {rec.state === 'no-mic' && <p className="error" role="alert">No microphone was found. Connect one, then press Record again.</p>}

      <div className="actions rec-actions">
        {recording ? (
          <button type="button" className="btn primary rec-btn is-recording" onClick={rec.stop}>
            <span className="rec-dot" aria-hidden="true" /> Stop
          </button>
        ) : (
          <button type="button" className="btn primary rec-btn" onClick={rec.start}
            disabled={busy || rec.state === 'starting' || rec.state === 'unsupported'}>
            {busy ? 'Listening to your answer…' : rec.state === 'starting' ? 'Starting…' : <><span className="rec-dot" aria-hidden="true" /> Record</>}
          </button>
        )}
        {recording && (
          <span className="rec-live" role="status">
            <span className="rec-meter" aria-hidden="true"><span style={{ transform: `scaleX(${rec.level})` }} /></span>
            <span className="num cap">{clock(rec.elapsed)} / {clock(max)}</span>
          </span>
        )}
        {!recording && !busy && (
          <button type="button" className="btn ghost" onClick={onSkip}>Can’t speak now</button>
        )}
      </div>
      <p className="hint">
        Press Record, read the sentence at your normal pace, then Stop. The recording is analysed and thrown away: only
        the scores are kept.
      </p>
    </div>
  )
}

function timingLine(s: SpeechResult): string | null {
  const t = s.timing
  if (!t || !t.span_ms) return null
  const parts = [`${(t.span_ms / 1000).toFixed(1)} s`]
  if (t.words_per_min) parts.push(`${Math.round(t.words_per_min)} words a minute`)
  parts.push(t.pause_count ? `${t.pause_count} long ${t.pause_count === 1 ? 'pause' : 'pauses'}` : 'no long pauses')
  if (t.onset_ms != null && t.onset_ms >= 1500) parts.push(`started after ${(t.onset_ms / 1000).toFixed(1)} s`)
  return parts.join(' · ')
}

function Sounds({ word }: { word: SpeechWord }) {
  return (
    <p className="speech-sounds">
      <span className="cap">Sounds in <span lang="es">“{word.text}”</span>:</span>{' '}
      {word.phones.map((ph, i) => (
        <span key={i} className={`sound ${band(ph.prob)}`} title={`${Math.round(ph.prob * 100)} %`}>/{ph.ipa}/</span>
      ))}
      {word.omitted && <span className="cap"> Not heard.</span>}
    </p>
  )
}

/** A scored reading: each word coloured by how clearly it came through; tap one for its sounds. */
export function SpeechResultView({ item, speak }: { item: AssessmentItem; speak?: (text: string) => void }) {
  const [open, setOpen] = useState<number | null>(null)
  if (item.skipped) return <p className="q-your">Skipped: not scored.</p>
  const s = item.speech
  if (!s) return null
  const timing = timingLine(s)
  const targets = new Set(s.targets)
  return (
    <div className="speech-result">
      {s.words.length > 0 && (
        <>
          <p className="speech-words" lang="es" role="group" aria-label="Your reading, word by word">
            {s.words.map((w, i) => {
              const b = w.omitted ? 'weak' : band(w.prob)
              return (
                <button key={i} type="button" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}
                  className={`sw ${b}${w.omitted ? ' omitted' : ''}${targets.has(w.text) ? ' target' : ''}`}
                  aria-label={`${w.text}: ${w.omitted ? 'skipped' : BAND_LABEL[b]}`}>
                  {w.text}
                </button>
              )
            })}
          </p>
          {open !== null && s.words[open] && <Sounds word={s.words[open]} />}
          <p className="speech-legend cap">
            <span className="sw-key good" /> clear <span className="sw-key close" /> close <span className="sw-key weak" /> try again · tap a word for its sounds
          </p>
        </>
      )}
      <p className="q-your">We heard: <span lang="es">“{s.transcript}”</span></p>
      {timing && <p className="meta num">{timing}</p>}
      {speak && item.payload.tts && (
        <button type="button" className="linkish small" onClick={() => speak(item.payload.tts!)}><PlayIcon /> Hear it read</button>
      )}
    </div>
  )
}

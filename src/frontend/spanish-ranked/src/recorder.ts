import { useCallback, useEffect, useRef, useState } from 'react'

/** Microphone recording for speaking questions. The recording goes only to this app's server, which
 * has it analysed by the speech service and keeps the scores, never the audio.
 *
 * Browsers allow the microphone only in a secure context: HTTPS, or localhost / 127.0.0.1. Opened over
 * plain http on a LAN address, recording is unavailable and speaking questions are left out. */

export type RecorderState = 'idle' | 'starting' | 'recording' | 'denied' | 'no-mic' | 'unsupported'

export function recordingSupported(): boolean {
  return typeof window !== 'undefined' && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia
    && typeof MediaRecorder !== 'undefined'
}

/** Opus in WebM (Chrome, Firefox, Edge) or AAC in MP4 (Safari): the speech service decodes either. */
function pickMime(): string | undefined {
  return ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find((t) => MediaRecorder.isTypeSupported(t))
}

type Live = {
  recorder?: MediaRecorder
  stream?: MediaStream
  ctx?: AudioContext
  raf?: number
  timer?: number
  discard?: boolean
}

/** `onDone` gets the recording when it stops (by Stop or after `maxSeconds`). */
export function useRecorder(onDone: (audio: Blob) => void, maxSeconds = 15) {
  const [state, setState] = useState<RecorderState>(() => (recordingSupported() ? 'idle' : 'unsupported'))
  const [level, setLevel] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const live = useRef<Live>({})
  const done = useRef(onDone)

  useEffect(() => {
    done.current = onDone
  })

  const release = useCallback(() => {
    const l = live.current
    l.stream?.getTracks().forEach((t) => t.stop())
    if (l.ctx && l.ctx.state !== 'closed') void l.ctx.close()
    if (l.raf) cancelAnimationFrame(l.raf)
    if (l.timer) clearTimeout(l.timer)
    live.current = { discard: l.discard }
  }, [])

  const stop = useCallback(() => {
    const r = live.current.recorder
    if (r && r.state === 'recording') r.stop()
  }, [])

  // Leaving the question mid-recording drops the recording and frees the microphone.
  useEffect(() => () => {
    live.current.discard = true
    stop()
    release()
  }, [stop, release])

  const start = useCallback(async () => {
    if (live.current.recorder) return
    setState('starting')
    setElapsed(0)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      })
      const mime = pickMime()
      const recorder = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 64000 } : undefined)
      const chunks: Blob[] = []
      recorder.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data)
      }
      recorder.onstop = () => {
        const discard = live.current.discard
        release()
        live.current = {}
        setLevel(0)
        setState('idle')
        if (!discard && chunks.length) done.current(new Blob(chunks, { type: recorder.mimeType || mime || 'audio/webm' }))
      }

      // Level meter: so the learner can see the microphone hears them.
      const ctx = new AudioContext()
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 1024
      ctx.createMediaStreamSource(stream).connect(analyser)
      const samples = new Float32Array(analyser.fftSize)
      const began = performance.now()
      const tick = () => {
        analyser.getFloatTimeDomainData(samples)
        let sum = 0
        for (const s of samples) sum += s * s
        setLevel(Math.min(1, Math.sqrt(sum / samples.length) * 5))
        setElapsed((performance.now() - began) / 1000)
        live.current.raf = requestAnimationFrame(tick)
      }

      live.current = { recorder, stream, ctx, timer: window.setTimeout(stop, maxSeconds * 1000) }
      recorder.start()
      live.current.raf = requestAnimationFrame(tick)
      setState('recording')
    } catch (err) {
      release()
      live.current = {}
      const name = (err as DOMException).name
      setState(name === 'NotAllowedError' || name === 'SecurityError' ? 'denied' : name === 'NotFoundError' ? 'no-mic' : 'unsupported')
    }
  }, [maxSeconds, release, stop])

  return { state, level, elapsed, start, stop }
}

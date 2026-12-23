import { useEffect, useRef } from 'react'

type Ember = { x: number; y: number; vx: number; vy: number; size: number; born: number; life: number; phase: number }

const SWEEP = 0.45 // seconds; matches the `ignite` animation in Question.css
const GLOW = 1.1
const MAX_RUN = 5

const rand = (min: number, max: number) => min + Math.random() * (max - min)

function motionReduced() {
  return document.documentElement.dataset.motion === 'reduce' || window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function sprite(stops: [number, string][]) {
  const c = document.createElement('canvas')
  c.width = c.height = 64
  const g = c.getContext('2d')!
  const fill = g.createRadialGradient(32, 32, 0, 32, 32, 32)
  for (const [at, color] of stops) fill.addColorStop(at, color)
  g.fillStyle = fill
  g.fillRect(0, 0, 64, 64)
  return c
}

/** Embers rising off whatever `target` matches, for a right answer. `run` is how many were right in a row:
 * a longer run throws more. */
export default function Embers({ target, run }: { target: string; run: number }) {
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current
    const g = canvas?.getContext('2d')
    const lit = canvas?.parentElement?.querySelector(target)
    if (!canvas || !g || !lit || motionReduced()) return

    const width = window.innerWidth
    const height = window.innerHeight
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = width * dpr
    canvas.height = height * dpr
    g.scale(dpr, dpr)

    const lines = [...lit.getClientRects()]
    const box = lit.getBoundingClientRect()
    const total = lines.reduce((sum, l) => sum + l.width, 0)
    const lamp = getComputedStyle(canvas).getPropertyValue('--lamp').trim()
    const fade = (pct: number) => `color-mix(in srgb, ${lamp} ${pct}%, transparent)`
    const dot = sprite([[0, '#fffaf0'], [0.16, lamp], [0.32, fade(28)], [1, fade(0)]])
    const glow = sprite([[0, fade(100)], [0.35, fade(52)], [0.7, fade(12)], [1, fade(0)]])

    // A small word would vanish behind a full-size burst.
    const room = Math.min(1, Math.max(0.3, total / 260))
    const scale = Math.min(1, Math.max(0.55, box.height / 70))
    const count = Math.round((34 + 14 * Math.min(run, MAX_RUN)) * room)
    const embers: Ember[] = Array.from({ length: count }, () => {
      // Each one leaves as the sweep passes its spot, line by line.
      const at = Math.random() * total
      let line = lines[0]
      let along = at
      for (const l of lines) {
        line = l
        if (along <= l.width) break
        along -= l.width
      }
      const quick = Math.random() < 0.3
      return {
        x: line.left + along,
        y: line.top + line.height * rand(0.3, 0.75),
        vx: rand(-1, 1) * (quick ? 90 : 26),
        vy: quick ? rand(-300, -170) : rand(-150, -60),
        size: scale * (quick ? rand(7, 12) : rand(10, 26)),
        born: (at / total) * SWEEP + rand(0, 0.12),
        life: quick ? rand(0.5, 0.9) : rand(1, 2.1),
        phase: rand(0, Math.PI * 2),
      }
    })
    const end = Math.max(GLOW, ...embers.map((e) => e.born + e.life))

    let frame = 0
    let last = performance.now()
    let t = 0
    const draw = (now: number) => {
      const dt = Math.min(0.04, (now - last) / 1000)
      last = now
      t += dt
      g.clearRect(0, 0, width, height)
      g.globalCompositeOperation = 'lighter'

      if (t < GLOW) {
        const swell = Math.sin(Math.PI * Math.sqrt(t / GLOW))
        const w = box.width + 520
        const h = box.height + 380
        g.globalAlpha = 0.34 * swell
        g.drawImage(glow, box.left + box.width / 2 - w / 2, box.top + box.height / 2 - h / 2, w, h)
      }

      for (const e of embers) {
        const age = t - e.born
        if (age < 0 || age > e.life) continue
        const drag = Math.exp(-0.9 * dt)
        e.vx *= drag
        e.vy = e.vy * drag - 16 * dt
        e.x += (e.vx + Math.sin(age * 4 + e.phase) * 14) * dt
        e.y += e.vy * dt
        const left = 1 - age / e.life
        const size = e.size * (0.45 + 0.55 * left)
        g.globalAlpha = Math.min(1, left * 1.6) * (0.8 + 0.2 * Math.sin(age * 22 + e.phase))
        g.drawImage(dot, e.x - size / 2, e.y - size / 2, size, size)
      }
      if (t < end) frame = requestAnimationFrame(draw)
      else g.clearRect(0, 0, width, height)
    }
    frame = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(frame)
  }, [target, run])

  return <canvas ref={ref} className="q-embers" aria-hidden="true" />
}

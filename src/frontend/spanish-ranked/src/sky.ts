type Rgb = [number, number, number]

/** The light at one hour. `tone` darkens and colours the photo, `glow` lifts it; each runs from the sky down to the ground. */
type Light = { at: number; tone: [Rgb, Rgb]; glow: [Rgb, Rgb] }

// Fixed hours, not the real sunset: that would mean asking where the learner is.
const DAY: Light[] = [
  { at: 0, tone: [[112, 122, 168], [96, 106, 146]], glow: [[12, 14, 24], [4, 5, 10]] },
  { at: 5, tone: [[112, 122, 168], [96, 106, 146]], glow: [[12, 14, 24], [4, 5, 10]] },
  { at: 6.75, tone: [[225, 190, 205], [205, 175, 180]], glow: [[58, 26, 30], [44, 22, 12]] },
  { at: 9, tone: [[226, 240, 255], [226, 238, 245]], glow: [[34, 50, 64], [22, 32, 34]] },
  { at: 13, tone: [[255, 255, 255], [255, 255, 250]], glow: [[36, 44, 48], [30, 30, 20]] },
  { at: 16.5, tone: [[255, 246, 228], [255, 240, 214]], glow: [[36, 30, 20], [34, 24, 8]] },
  { at: 19, tone: [[255, 196, 150], [255, 190, 130]], glow: [[52, 20, 6], [36, 14, 0]] },
  { at: 20.75, tone: [[176, 138, 188], [170, 130, 150]], glow: [[24, 8, 22], [8, 0, 0]] },
  { at: 22.25, tone: [[112, 122, 168], [96, 106, 146]], glow: [[12, 14, 24], [4, 5, 10]] },
  { at: 24, tone: [[112, 122, 168], [96, 106, 146]], glow: [[12, 14, 24], [4, 5, 10]] },
]

/** The wash for a time of day (0 to 24), as the CSS variables .scene paints with. */
export function skyAt(hour: number): Record<string, string> {
  const next = Math.max(1, DAY.findIndex((l) => l.at >= hour))
  const [a, b] = [DAY[next - 1], DAY[next]]
  const t = (hour - a.at) / (b.at - a.at)
  const mix = (from: Rgb, to: Rgb) => `rgb(${from.map((v, i) => Math.round(v + (to[i] - v) * t)).join(' ')})`
  return {
    '--tone': `linear-gradient(${mix(a.tone[0], b.tone[0])}, ${mix(a.tone[1], b.tone[1])})`,
    '--glow': `linear-gradient(${mix(a.glow[0], b.glow[0])}, ${mix(a.glow[1], b.glow[1])})`,
  }
}

/** How long ago a day feels: Today, Yesterday, Monday, then the date. */
export function dayLabel(iso: string): string {
  const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const at = new Date(iso)
  const days = Math.round((midnight(new Date()) - midnight(at)) / 86_400_000)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  if (days < 7) return at.toLocaleDateString('en', { weekday: 'long' })
  return at.toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: days > 300 ? 'numeric' : undefined })
}

/** The same, inside a sentence: "today", "on Monday". */
export function onDay(iso: string): string {
  const label = dayLabel(iso)
  return label === 'Today' || label === 'Yesterday' ? label.toLowerCase() : `on ${label}`
}

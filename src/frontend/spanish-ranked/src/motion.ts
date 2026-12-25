import { flushSync } from 'react-dom'

export function motionReduced() {
  return document.documentElement.dataset.motion === 'reduce' || window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** Cross-fades from the current screen to the one `update` leads to, where the browser can. */
export function smoothly(update: () => void) {
  if (motionReduced() || !document.startViewTransition) update()
  else document.startViewTransition(() => flushSync(update))
}

const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

type Turnstile = {
  render: (box: HTMLElement, options: Record<string, unknown>) => string | undefined
  reset: (id: string) => void
  remove: (id: string) => void
}
declare global {
  interface Window { turnstile?: Turnstile }
}

export type TurnstileWidget = { reset: () => void; remove: () => void }

let loading: Promise<Turnstile> | undefined

/** Only loaded on a demo with a bot check, so self-hosted installs never contact Cloudflare. */
function load(): Promise<Turnstile> {
  loading ??= new Promise<Turnstile>((resolve, reject) => {
    const script = document.createElement('script')
    const fail = () => {
      loading = undefined
      script.remove()
      reject(new Error('Turnstile did not load'))
    }
    script.src = SCRIPT
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : fail())
    script.onerror = fail
    document.head.append(script)
  })
  return loading
}

/** Cloudflare's check that the visitor is a person. It stays invisible unless it needs a click. */
export async function showTurnstile(box: HTMLElement, sitekey: string, on: {
  signal: AbortSignal
  onToken: (token: string | null) => void
  onInteractive: (waiting: boolean) => void
  onError: () => void
}): Promise<TurnstileWidget | null> {
  const turnstile = await load()
  if (on.signal.aborted) return null
  const id = turnstile.render(box, {
    sitekey,
    theme: 'dark',
    appearance: 'interaction-only',
    callback: on.onToken,
    'expired-callback': () => on.onToken(null), // it then fetches a new one by itself
    'before-interactive-callback': () => on.onInteractive(true),
    'after-interactive-callback': () => on.onInteractive(false),
    'error-callback': () => {
      on.onToken(null)
      on.onError()
      return true
    },
  })
  if (!id) throw new Error('Turnstile did not start')
  return { reset: () => turnstile.reset(id), remove: () => turnstile.remove(id) }
}

import { useEffect, useRef, useState } from 'react'
import { api, ApiError, setCsrfToken, type User } from './api'
import { REPO_URL } from './demo'
import { showTurnstile, type TurnstileWidget } from './turnstile'

const CHECK_FAILED = 'The check that you’re not a bot didn’t load. Turn off any blocker for this page, then reload it.'

/** Takes the place of signing in. The visit only starts on the button, so link previews and crawlers start none. */
export default function DemoStart({ ended, onStarted }: { ended: boolean; onStarted: (user: User) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // null until the bot check has passed; '' when this server has none.
  const [token, setToken] = useState<string | null>(null)
  const [waitlist, setWaitlist] = useState('')
  const [interactive, setInteractive] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const widget = useRef<TurnstileWidget | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    api.aboutDemo(signal).then(async ({ turnstile_site_key: key, waitlist_url }) => {
      setWaitlist(waitlist_url)
      if (!key) return setToken('')
      const shown = await showTurnstile(box.current!, key, {
        signal,
        onToken: (t) => {
          setToken(t)
          // A refused start also fetches a new token, and its message has to stay.
          if (t) setError((e) => (e === CHECK_FAILED ? null : e))
        },
        onInteractive: setInteractive,
        onError: () => setError(CHECK_FAILED),
      })
      widget.current = shown
    }).catch((err) => {
      if (!signal.aborted) setError(err instanceof ApiError ? err.message : CHECK_FAILED)
    })
    return () => {
      controller.abort()
      widget.current?.remove()
      widget.current = null
    }
  }, [])

  async function start() {
    if (token === null) return
    setBusy(true)
    setError(null)
    try {
      await api.startDemo(token)
      const user = await api.me()
      setCsrfToken(user.csrf_token)
      onStarted(user)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong.')
      setBusy(false)
      if (widget.current) { // a token only works once
        setToken(null)
        widget.current.reset()
      }
    }
  }

  return (
    <section className="demo-start">
      {ended && <p className="notice" role="status">Your demo visit has ended, and what you entered was deleted.</p>}
      <h1>Remember the Spanish you already met</h1>
      <p className="lede">
        You hear a word in a song or a class, and a week later it’s gone. Language AI keeps the words you come across,
        quizzes you on them before you forget, and shows how far you’ve come.
      </p>
      <div className="actions">
        <button className="btn primary" onClick={start} disabled={busy || token === null}>
          {busy ? 'Getting it ready…' : token !== null || error ? 'Try the demo' : interactive ? 'Tick the box below first' : 'Checking your browser…'}
        </button>
        <a className="btn" href={REPO_URL} target="_blank" rel="noreferrer">See the code on GitHub</a>
      </div>
      <div ref={box} className="demo-check" />
      {error && <p className="error" role="alert">{error}</p>}
      {waitlist && (
        <p className="demo-waitlist">
          {ended ? 'Want to keep your words next time?' : 'Don’t want to host it yourself?'}{' '}
          <a href={waitlist} target="_blank" rel="noreferrer">Join the waitlist for a hosted version</a>
        </p>
      )}
      <p className="demo-note">
        No account needed. You get your own copy with six weeks of made-up study, deleted after 2 hours. Sentences you
        write in a quiz are sent to Anthropic’s Claude for grading, so leave out anything personal. You can have 5
        quizzes graded a day.
      </p>
      <p className="demo-note">
        Uses your network address and cookies to limit use and keep bots out.{' '}
        <a href="#privacy">Read more<span className="sr"> in the privacy policy</span></a>
      </p>
    </section>
  )
}

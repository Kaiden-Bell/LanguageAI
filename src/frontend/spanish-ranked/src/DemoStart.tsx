import { useState } from 'react'
import { api, ApiError, setCsrfToken, type User } from './api'
import { REPO_URL } from './demo'

/** Takes the place of signing in. The visit only starts on the button, so link previews and crawlers start none. */
export default function DemoStart({ ended, onStarted }: { ended: boolean; onStarted: (user: User) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function start() {
    setBusy(true)
    setError(null)
    try {
      await api.startDemo()
      const user = await api.me()
      setCsrfToken(user.csrf_token)
      onStarted(user)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong.')
      setBusy(false)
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
        <button className="btn primary" onClick={start} disabled={busy}>{busy ? 'Getting it ready…' : 'Try the demo'}</button>
        <a className="btn" href={REPO_URL} target="_blank" rel="noreferrer">See the code on GitHub</a>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <p className="demo-note">
        No account needed. You get your own copy with six weeks of made-up study, deleted after 2 hours. Sentences you
        write in a quiz are sent to Anthropic’s Claude for grading, so leave out anything personal.
      </p>
    </section>
  )
}

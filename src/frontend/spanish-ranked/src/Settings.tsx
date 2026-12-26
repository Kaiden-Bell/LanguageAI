import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { api, ApiError, type ApiKey, type Theme, type UserSettings } from './api'
import { onDay } from './dates'
import { useDemo } from './demo'
import { useRecorder } from './recorder'
import { DEFAULT_RATE, useSpanishVoice } from './speech'
import './Settings.css'

type Props = {
  username: string
  onSignOut: () => void
  onMotion: (motion: UserSettings['motion']) => void
  onTheme: (theme: string) => void
  onReset: (message: string) => void
}

const LENGTHS = [3, 4, 5, 6, 7, 8, 10]
const SAMPLE = 'Hola. Te extraño mucho, y quiero volver pronto.'

function message(err: unknown, fallback: string) {
  return err instanceof ApiError ? err.messages.join(' ') : fallback
}

/** What the settings are about on the left, the settings on the right. */
function Section({ id, title, children }: { id: string; title: ReactNode; children: ReactNode }) {
  return (
    <section className="set" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <div className="set-body">{children}</div>
    </section>
  )
}

function Saved({ show }: { show: boolean }) {
  return <span className="cap saved-flag" role="status">{show ? 'Saved' : ''}</span>
}

function PasswordForm() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (next !== confirm) return setError('The new passwords do not match.')
    setBusy(true)
    setError(null)
    try {
      await api.changePassword(current, next)
      setCurrent('')
      setNext('')
      setConfirm('')
      setDone(true)
    } catch (err) {
      setError(message(err, 'Could not change the password.'))
    }
    setBusy(false)
  }

  return (
    <form onSubmit={submit} className="settings-form">
      <h3>Change password</h3>
      <label className="field">
        <span>Current password</span>
        <input type="password" value={current} onChange={(e) => { setCurrent(e.target.value); setDone(false) }} autoComplete="current-password" required />
      </label>
      <div className="row2">
        <label className="field">
          <span>New password</span>
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" minLength={12} maxLength={128} required />
        </label>
        <label className="field">
          <span>Confirm new password</span>
          <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" required />
        </label>
      </div>
      <p className="hint">At least 12 characters. Changing it signs out your other devices.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {done && <p className="notice" role="status">Password changed. Other devices were signed out.</p>}
      <div className="actions">
        <button className="btn" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Change password'}</button>
      </div>
    </form>
  )
}

function SignOutOthers() {
  const [result, setResult] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function run() {
    setBusy(true)
    try {
      const r = await api.signOutOthers()
      setResult(r.signed_out === 0 ? 'No other devices were signed in.' : `Signed out ${r.signed_out} other ${r.signed_out === 1 ? 'device' : 'devices'}.`)
    } catch (err) {
      setResult(message(err, 'Could not sign out other devices.'))
    }
    setBusy(false)
  }
  return (
    <div className="settings-row">
      <div>
        <h3>Other devices</h3>
        <p className="meta">End every sign-in except this one, for example a phone you lost or a shared computer.</p>
        {result && <p className="cap" role="status">{result}</p>}
      </div>
      <button className="btn" onClick={run} disabled={busy}>{busy ? 'Signing out…' : 'Sign out other devices'}</button>
    </div>
  )
}

/** Keys for scripts and assistants (docs/API.md). */
function ApiKeys() {
  const [keys, setKeys] = useState<ApiKey[] | null>(null)
  const [name, setName] = useState('')
  const [made, setMade] = useState<{ id: number; name: string; key: string } | null>(null)
  const [copied, setCopied] = useState(false)
  const [revoking, setRevoking] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    api.apiKeys(controller.signal).then(setKeys).catch((err) => {
      if (err.name !== 'AbortError') setError(message(err, 'Could not load your API keys.'))
    })
    return () => controller.abort()
  }, [])

  async function create(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { key, ...created } = await api.createApiKey(name)
      setKeys((old) => [created, ...(old ?? [])])
      setMade({ id: created.id, name: created.name, key })
      setCopied(false)
      setName('')
    } catch (err) {
      setError(message(err, 'Could not create the key.'))
    }
    setBusy(false)
  }

  async function revoke(id: number) {
    setBusy(true)
    setError(null)
    try {
      await api.revokeApiKey(id)
      setKeys((old) => old && old.filter((k) => k.id !== id))
      if (made?.id === id) setMade(null)
      setRevoking(null)
    } catch (err) {
      setError(message(err, 'Could not revoke the key.'))
    }
    setBusy(false)
  }

  return (
    <Section id="st-api" title="API keys">
      <p className="meta">
        Let a script or an assistant add words and log study for you. A key can’t delete anything, take quizzes or change settings.
        Changing your password leaves keys working: revoke the ones you no longer use.
      </p>
      <form onSubmit={create} className="settings-form set-key-form">
        <label className="field">
          <span>What is it for?</span>
          <input value={name} maxLength={60} autoComplete="off" placeholder="My assistant" onChange={(e) => setName(e.target.value)} required />
        </label>
        <button className="btn" type="submit" disabled={busy || !name.trim()}>Create key</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {made && (
        <div className="notice" role="status">
          <label className="field">
            <span>Key for {made.name}. Copy it now: it won’t be shown again.</span>
            <input className="set-key" readOnly value={made.key} onFocus={(e) => e.target.select()} />
          </label>
          <div className="actions">
            {/* Browsers only offer the clipboard over HTTPS or on localhost. */}
            {navigator.clipboard && (
              <button type="button" className="btn" onClick={() => navigator.clipboard.writeText(made.key).then(() => setCopied(true), () => {})}>
                {copied ? 'Copied' : 'Copy key'}
              </button>
            )}
            <button type="button" className="btn ghost" onClick={() => setMade(null)}>Done</button>
          </div>
        </div>
      )}
      {!!keys?.length && (
        <ul className="set-keys">
          {keys.map((k) => (
            <li key={k.id} className="settings-row">
              <div>
                <h3>{k.name}</h3>
                <p className="meta"><code>{k.prefix}…</code> · {k.last_used_at ? `last used ${onDay(k.last_used_at)}` : 'never used'}</p>
              </div>
              {revoking === k.id ? (
                <span className="actions">
                  <button type="button" className="btn danger-btn" disabled={busy} onClick={() => revoke(k.id)}>Revoke</button>
                  <button type="button" className="btn ghost" autoFocus disabled={busy} onClick={() => setRevoking(null)}>Keep it</button>
                </span>
              ) : (
                <button type="button" className="btn ghost" onClick={() => setRevoking(k.id)}>Revoke…<span className="sr"> {k.name}</span></button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

function ResetAll({ onReset }: { onReset: Props['onReset'] }) {
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await api.resetAll(password, confirm)
      const d = r.deleted
      onReset(`All data was reset: ${d.study_sessions} study sessions, ${d.words} words and phrases and ${d.quizzes} quizzes deleted. You are starting fresh.`)
    } catch (err) {
      setError(message(err, 'Could not reset your data.'))
      setBusy(false)
    }
  }

  return (
    <Section id="st-reset" title="Reset all data">
      <p className="meta">
        Deletes every study session, your word bank, all quizzes, warm-ups and boss battles, your XP, rank and streak.
        Your account, these settings and the downloaded dictionary data stay. <strong>This can’t be undone.</strong>
      </p>
      {!open ? (
        <div className="actions">
          <button className="btn danger-btn" onClick={() => setOpen(true)}>Reset all data…</button>
        </div>
      ) : (
        <form onSubmit={submit} className="settings-form">
          <div className="row2">
            <label className="field">
              <span>Your password</span>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
            </label>
            <label className="field">
              <span>Type RESET to confirm</span>
              <input value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" spellCheck={false} required />
            </label>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
          <div className="actions">
            <button className="btn danger-btn" type="submit" disabled={busy || confirm.trim() !== 'RESET' || !password}>
              {busy ? 'Deleting…' : 'Delete everything'}
            </button>
            <button className="btn ghost" type="button" onClick={() => { setOpen(false); setPassword(''); setConfirm(''); setError(null) }}>
              Cancel
            </button>
          </div>
        </form>
      )}
    </Section>
  )
}

/** Record a few seconds and play them back, before the first speaking question. Stays in the browser. */
function MicTest() {
  const [url, setUrl] = useState<string | null>(null)
  const [service, setService] = useState<'ok' | 'down' | null>(null)
  const rec = useRecorder((audio) => setUrl(URL.createObjectURL(audio)), 4)

  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url)
  }, [url])

  useEffect(() => {
    const controller = new AbortController()
    api.systemStatus(controller.signal).then((s) => setService(s.speech)).catch(() => {})
    return () => controller.abort()
  }, [])

  return (
    <div className="settings-row mic-test">
      <div>
        <h3>Microphone check</h3>
        {rec.state === 'unsupported' ? (
          <p className="meta">This browser can’t record here. Microphones work only over HTTPS, or with the app opened on this computer (localhost).</p>
        ) : (
          <p className="meta">Records four seconds and plays them back. This test stays in your browser.</p>
        )}
        {rec.state === 'denied' && <p className="error" role="alert">Microphone access is blocked. Allow it in the browser’s site settings.</p>}
        {rec.state === 'no-mic' && <p className="error" role="alert">No microphone was found.</p>}
        {service === 'down' && (
          <p className="notice" role="status">The speech service isn’t running on the server, so quizzes skip speaking questions for now.</p>
        )}
        {url && <audio controls src={url} className="mic-playback" />}
      </div>
      {rec.state === 'recording' ? (
        <span className="rec-live" role="status">
          <span className="rec-meter" aria-hidden="true"><span style={{ transform: `scaleX(${rec.level})` }} /></span>
          <button className="btn" onClick={rec.stop}>Stop</button>
        </span>
      ) : (
        <button className="btn" onClick={() => { setUrl(null); void rec.start() }}
          disabled={rec.state === 'unsupported' || rec.state === 'starting'}>
          {url ? 'Record again' : 'Test microphone'}
        </button>
      )}
    </div>
  )
}

/** Themes unlock as you win boss battles. Each card previews its palette with the theme's own tokens. */
function Appearance({ current, onPick, saved }: { current: string; onPick: (id: string) => void; saved: boolean }) {
  const [themes, setThemes] = useState<Theme[] | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    api.themes(controller.signal).then(setThemes).catch(() => {})
    return () => controller.abort()
  }, [])
  const open = themes?.filter((t) => t.unlocked).length ?? 0
  return (
    <Section id="st-look" title={<>Appearance <Saved show={saved} /></>}>
      {!themes ? <p className="status">Loading…</p> : (
        <ul className="theme-grid" role="radiogroup" aria-label="Theme">
          {themes.map((t) => (
            <li key={t.id}>
              <button type="button" role="radio" aria-checked={current === t.id} disabled={!t.unlocked}
                className="theme-card" onClick={() => onPick(t.id)}>
                <span className="theme-preview" data-theme={t.id} aria-hidden="true"
                  style={t.scene ? { backgroundImage: `linear-gradient(to top, var(--bg) 20%, transparent), url(/scenes/${t.scene}.webp)` } : undefined}>
                  <span className="tp-ink">Aa</span>
                  <span className="tp-accent" />
                  <span className="tp-surface" />
                </span>
                <span className="theme-name">{t.label}</span>
                <span className="theme-meta">
                  {t.unlocked ? (current === t.id ? 'In use' : t.scene ? 'Palette and scene' : 'Palette') : `Unlocks at ${t.rank_name}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {themes && open < themes.length && (
        <p className="hint num">{open} of {themes.length} unlocked. Win a boss battle to rank up and unlock the next one. A theme with a scene keeps its own photo behind Today.</p>
      )}
    </Section>
  )
}

export default function Settings({ username, onSignOut, onMotion, onTheme, onReset }: Props) {
  const voice = useSpanishVoice()
  const demo = useDemo()
  const [prefs, setPrefs] = useState<UserSettings | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    api.settings(controller.signal).then(setPrefs).catch((err) => {
      if (err.name !== 'AbortError') setError(message(err, 'Could not load your settings.'))
    })
    return () => controller.abort()
  }, [])

  async function update(patch: Partial<UserSettings>, key: string) {
    if (!prefs) return
    setPrefs({ ...prefs, ...patch })
    setError(null)
    try {
      const next = await api.saveSettings(patch)
      setPrefs(next)
      if (patch.motion) onMotion(next.motion)
      if (patch.theme) onTheme(next.theme)
      setSaved(key)
      setTimeout(() => setSaved((k) => (k === key ? null : k)), 1800)
    } catch (err) {
      setError(message(err, 'Could not save that setting.'))
    }
  }

  return (
    <>
      <header className="page-head">
        <h1>Settings</h1>
      </header>
      {error && <p className="error" role="alert">{error}</p>}

      <div className="settings">
        <Section id="st-practice" title="Practice">
          {!prefs ? <p className="status">Loading…</p> : (
            <>
              <div className="row2">
                <label className="field">
                  <span>Questions per quiz <Saved show={saved === 'quiz'} /></span>
                  <select value={prefs.quiz_items} onChange={(e) => update({ quiz_items: Number(e.target.value) }, 'quiz')}>
                    {LENGTHS.map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span>Questions per warm-up <Saved show={saved === 'warmup'} /></span>
                  <select value={prefs.warmup_items} onChange={(e) => update({ warmup_items: Number(e.target.value) }, 'warmup')}>
                    {LENGTHS.map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </label>
              </div>
              <p className="hint">Sentence practice always has 3. A small word bank may give a shorter quiz: questions are never padded.</p>
              <label className="toggle">
                <input type="checkbox" checked={prefs.listening} onChange={(e) => update({ listening: e.target.checked }, 'listening')} />
                <span>
                  Listening questions <Saved show={saved === 'listening'} />
                  <span className="hint">Turn off if you practise where you can’t play sound. Boss battles then skip their listening stage.</span>
                </span>
              </label>
              {!demo && <label className="toggle">
                <input type="checkbox" checked={prefs.speaking} onChange={(e) => update({ speaking: e.target.checked }, 'speaking')} />
                <span>
                  Speaking questions <Saved show={saved === 'speaking'} />
                  <span className="hint">
                    Read sentences aloud and get each sound scored. Needs a microphone and the speech service. Recordings are
                    analysed on your server and thrown away; only the scores are kept.
                  </span>
                </span>
              </label>}
              {!demo && prefs.speaking && <MicTest />}
            </>
          )}

          <h3>Spanish voice on this device</h3>
          {voice.checked && voice.voices.length === 0 ? (
            <p className="meta">This browser has no Spanish voice, so listening questions are skipped here. Installing a Spanish voice in your system settings, or another browser, adds one.</p>
          ) : (
            <>
              <div className="row2">
                <label className="field">
                  <span>Voice</span>
                  <select value={voice.voice?.voiceURI ?? ''} onChange={(e) => voice.setVoice(e.target.value || null)}>
                    {voice.voices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name} ({v.lang})</option>)}
                  </select>
                </label>
                <label className="field">
                  <span>Speed: <span className="num">{voice.rate.toFixed(2)}×</span></span>
                  <input type="range" min={0.5} max={1.3} step={0.05} value={voice.rate}
                    onChange={(e) => voice.setRate(Number(e.target.value))} aria-valuetext={`${voice.rate.toFixed(2)} times`} />
                </label>
              </div>
              <div className="actions">
                <button className="btn" onClick={() => voice.speak(SAMPLE)}>▶ Play a sample</button>
                <button className="btn ghost" onClick={() => voice.speak(SAMPLE, true)}>Slowly</button>
                {voice.rate !== DEFAULT_RATE && <button className="btn ghost" onClick={() => voice.setRate(DEFAULT_RATE)}>Reset speed</button>}
              </div>
              <p className="hint">Kept on this device only, because each phone and browser offers different voices.</p>
            </>
          )}
        </Section>

        {prefs && <Appearance current={prefs.theme} saved={saved === 'theme'} onPick={(id) => update({ theme: id }, 'theme')} />}

        <Section id="st-motion" title="Motion">
          {prefs && (
            <div className="field">
              <span id="motion-label">Animations <Saved show={saved === 'motion'} /></span>
              <div className="seg" role="group" aria-labelledby="motion-label">
                <button type="button" aria-pressed={prefs.motion === 'system'} onClick={() => update({ motion: 'system' }, 'motion')}>Follow my device</button>
                <button type="button" aria-pressed={prefs.motion === 'reduce'} onClick={() => update({ motion: 'reduce' }, 'motion')}>Always reduce</button>
              </div>
              <p className="hint">“Always reduce” turns off progress-bar and hover animations on every device you sign in on.</p>
            </div>
          )}
        </Section>

        {!demo && <Section id="st-account" title="Account">
          <div className="settings-row">
            <p>Signed in as <strong>{username}</strong></p>
            <button className="btn" onClick={onSignOut}>Sign out</button>
          </div>
          <SignOutOthers />
          <PasswordForm />
        </Section>}

        {!demo && <ApiKeys />}
        {!demo && <ResetAll onReset={onReset} />}
      </div>
    </>
  )
}

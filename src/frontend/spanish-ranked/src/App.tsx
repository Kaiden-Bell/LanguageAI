import { useCallback, useEffect, useRef, useState } from 'react'
import './App.css'
import './Question.css'
import './Results.css'
import { api, QUIZ_GRADING_EVENT, setCsrfToken, setSignedOutHandler, type Award, type GradedNotice, type Theme, type User } from './api'
import Assessment from './Assessment'
import logo from './assets/logo.svg'
import Bar, { type View } from './Bar'
import ChangePassword from './ChangePassword'
import { DemoContext } from './demo'
import DemoStart from './DemoStart'
import DemoStrip from './DemoStrip'
import Login from './Login'
import NewSession from './NewSession'
import Notebook from './Notebook'
import Scene from './Scene'
import Boss from './Boss'
import Privacy from './Privacy'
import Progress from './Progress'
import { clearDraft } from './draft'
import Settings from './Settings'
import Toast from './Toast'
import Today from './Today'
import Warmup from './Warmup'

const KIND_LABEL: Record<GradedNotice['kind'], string> = { QUICK: 'Quiz', WARMUP: 'Warm-up', BOSS: 'Boss battle' }
const POLL_MS = 5000

function awardMessage(a: Award): string {
  if (a.awarded_xp === 0) return 'Session saved. You have reached today’s study XP limit, but it still counts toward your streak.'
  const bonus = a.multiplier > 1 ? ` (${a.base_xp} × ${a.multiplier.toFixed(2)} streak bonus)` : ''
  const capped = a.capped ? ' — today’s study XP limit reached' : ''
  return `Session saved: +${a.awarded_xp} XP${bonus}${capped}.`
}

function applyMotion(motion: 'system' | 'reduce') {
  if (motion === 'reduce') document.documentElement.dataset.motion = 'reduce'
  else delete document.documentElement.dataset.motion
}

function applyTheme(theme: string) {
  if (theme && theme !== 'alhambra') document.documentElement.dataset.theme = theme
  else delete document.documentElement.dataset.theme
}

/** Quizzes grading in the background: which are still going, and a notice when one finishes. */
function useGradingWatch(signedIn: boolean, onGraded: (n: GradedNotice) => void) {
  const [grading, setGrading] = useState<number[]>([])
  const ids = useRef<number[]>([])
  const since = useRef('')
  const graded = useRef(onGraded)
  useEffect(() => {
    graded.current = onGraded
  })

  const update = useCallback((next: number[]) => {
    ids.current = next
    setGrading(next)
  }, [])

  const check = useCallback((signal?: AbortSignal) => {
    return api.assessmentActivity(since.current, signal).then((a) => {
      for (const n of a.graded) if (ids.current.includes(n.id)) graded.current(n)
      update(a.grading)
      since.current = a.now
    })
  }, [update])

  // Quizzes left grading from an earlier visit are picked up at sign-in.
  useEffect(() => {
    if (!signedIn) return
    const controller = new AbortController()
    check(controller.signal).catch(() => {})
    const started = (e: Event) => {
      const id = (e as CustomEvent<{ id: number }>).detail.id
      if (!ids.current.includes(id)) update([...ids.current, id])
    }
    window.addEventListener(QUIZ_GRADING_EVENT, started)
    return () => {
      controller.abort()
      window.removeEventListener(QUIZ_GRADING_EVENT, started)
      ids.current = []
      since.current = '' // the next sign-in starts fresh; its first check replaces the list
    }
  }, [signedIn, check, update])

  const busy = grading.length > 0
  useEffect(() => {
    if (!busy) return
    const controller = new AbortController()
    const timer = setInterval(() => check(controller.signal).catch(() => {}), POLL_MS)
    return () => {
      clearInterval(timer)
      controller.abort()
    }
  }, [busy, check])

  return grading
}

/** Whether the address asks for the demo's privacy policy, so that it can be linked to. */
function usePrivacyPage() {
  const [open, setOpen] = useState(() => window.location.hash === '#privacy')
  useEffect(() => {
    const update = () => setOpen(window.location.hash === '#privacy')
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return open
}

function App() {
  const privacy = usePrivacyPage()
  // undefined = still checking for an existing session, null = signed out.
  const [user, setUser] = useState<User | null | undefined>(undefined)
  const [unreachable, setUnreachable] = useState(false)
  const [demo, setDemo] = useState(false)
  const [ended, setEnded] = useState(false) // a demo visit that ran out
  const [view, setView] = useState<View>('today')
  const [notice, setNotice] = useState<string>()
  const [visit, setVisit] = useState(0) // choosing the open place again starts it afresh
  const [firstTerm, setFirstTerm] = useState<string>()
  const [wordId, setWordId] = useState<number | null>(null)
  const [quizId, setQuizId] = useState<number | null>(null)
  const [toast, setToast] = useState<GradedNotice | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [theme, setTheme] = useState('alhambra')
  const [themes, setThemes] = useState<Theme[]>([])

  const signedOut = useCallback(() => {
    applyMotion('system')
    applyTheme('alhambra')
    setTheme('alhambra')
    setCsrfToken('')
    setUser(null)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let isDemo = false
    const health = api.health(controller.signal).then((h) => {
      isDemo = h.demo
      setDemo(h.demo)
    }).catch(() => {})
    api
      .me(controller.signal)
      .then(async (u) => {
        await health
        setCsrfToken(u.csrf_token)
        setUser(u)
      }, async (err) => {
        await health // so the sign-in form never flashes up in the demo
        throw err
      })
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 0) setUnreachable(true)
        setUser(null)
      })
      .finally(() => setSignedOutHandler(() => {
        signedOut()
        if (!isDemo) return // the draft waits for the learner to sign in again
        clearDraft()
        setView('today')
        setEnded(true)
      }))
    return () => controller.abort()
  }, [signedOut])

  async function logout() {
    await api.logout().catch(() => {})
    clearDraft()
    signedOut()
    setView('today')
    setNotice(undefined)
    setToast(null)
  }

  const openWord = (id: number) => {
    go('notebook')
    setWordId(id)
  }

  function go(next: View) {
    if (privacy) window.location.hash = ''
    setNotice(undefined)
    setFirstTerm(undefined)
    setWordId(null)
    setQuizId(null)
    setVisit((v) => v + 1)
    setView(next)
    window.scrollTo({ top: 0 })
  }

  const logStudy = (term?: string) => {
    go('new')
    setFirstTerm(term)
  }

  const openQuiz = (id: number) => {
    go('quiz')
    setQuizId(id)
    setToast(null)
  }

  const signedIn = !!user && !user.must_change_password

  const grading = useGradingWatch(signedIn, (n) => {
    setToast(n)
    setRefresh((r) => r + 1) // today's XP, rank and skills changed
  })

  // Reduced motion and the theme from Settings apply on every device the learner signs in on.
  useEffect(() => {
    if (!signedIn) return
    const controller = new AbortController()
    api.settings(controller.signal).then((s) => {
      applyMotion(s.motion)
      applyTheme(s.theme)
      setTheme(s.theme)
    }).catch(() => {})
    api.themes(controller.signal).then(setThemes).catch(() => {})
    return () => controller.abort()
  }, [signedIn, refresh])

  const changeTheme = (id: string) => {
    applyTheme(id)
    setTheme(id)
  }
  const sceneId = themes.find((t) => t.id === theme)?.scene ?? null

  let body
  if (user === undefined) body = <p className="status">Loading…</p>
  else if (demo && privacy) body = <Privacy />
  else if (user === null) body = demo ? <DemoStart ended={ended} onStarted={setUser} /> : <Login onSignedIn={setUser} />
  else if (user.must_change_password) body = <ChangePassword onChanged={setUser} />
  else if (view === 'new')
    body = (
      <NewSession
        username={user.username}
        firstTerm={firstTerm}
        onSaved={(award) => {
          setNotice(awardMessage(award))
          setView('today')
          window.scrollTo({ top: 0 })
        }}
      />
    )
  else if (view === 'notebook') body = <Notebook key={visit} initialId={wordId} onStudy={() => go('new')} />
  else if (view === 'progress')
    body = <Progress refresh={refresh} onBack={() => go('today')} onBoss={() => go('boss')} />
  else if (view === 'quiz')
    body = (
      <Assessment
        key={visit}
        initialId={quizId}
        onStudy={() => go('new')}
        onDone={() => go('today')}
        onOpenWord={openWord}
        onThemes={() => go('settings')}
      />
    )
  else if (view === 'settings')
    body = (
      <Settings
        username={user.username}
        onSignOut={logout}
        onMotion={applyMotion}
        onTheme={changeTheme}
        onReset={(message) => {
          clearDraft()
          go('today')
          setNotice(message)
          changeTheme('alhambra')
        }}
      />
    )
  else if (view === 'boss')
    body = <Boss onDone={() => go('today')} onPractice={() => go('warmup')} onOpenWord={openWord} onThemes={() => go('settings')} />
  else if (view === 'warmup') body = <Warmup onDone={() => go('today')} onStudy={() => go('new')} onOpenWord={openWord} />
  else
    body = (
      <Today
        notice={notice}
        refresh={refresh}
        onStudy={logStudy}
        onAgain={() => go('warmup')}
        onProgress={() => go('progress')}
        onBoss={() => go('boss')}
        onReview={openQuiz}
        onOpenWord={openWord}
        onThemes={() => go('settings')}
      />
    )

  return (
    <DemoContext value={demo}>
    <div className="shell">
      <header className="top">
        <span className="brand-name">
          <img src={logo} alt="" width="28" height="28" />
          Language AI
        </span>
        {signedIn && <Bar view={view} grading={grading.length > 0} onGo={go} />}
      </header>
      <div className="frame">
      {demo && signedIn && <DemoStrip view={view} onGo={go} />}
      <main className="stage" data-view={signedIn ? view : 'signin'}>
        <Scene sceneId={signedIn ? sceneId : null} night={signedIn && theme === 'medianoche'} />
        <div className="view">
          {unreachable && <p className="error" role="alert">Cannot reach the backend.</p>}
          {body}
        </div>
      </main>
      </div>
      {toast && (
        <Toast onClose={() => setToast(null)} action={{ label: 'View results', onClick: () => openQuiz(toast.id) }}>
          <strong>{KIND_LABEL[toast.kind] ?? 'Quiz'} graded</strong>
          <span className="num">
            {toast.correct ?? 0} of {toast.total} correct{toast.awarded_xp > 0 && <> · +{toast.awarded_xp} XP</>}
          </span>
        </Toast>
      )}
    </div>
    </DemoContext>
  )
}

export default App

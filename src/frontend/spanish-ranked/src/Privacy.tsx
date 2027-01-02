import { useEffect, useRef } from 'react'
import { REPO_URL } from './demo'

/** What the public demo collects and why. Keep it true to app/demo.py, and change the date with the text. */
export default function Privacy() {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    window.scrollTo({ top: 0 })
    heading.current?.focus({ preventScroll: true })
  }, [])

  return (
    <article className="privacy">
      <p><a href="#">Back to the demo</a></p>
      <h1 ref={heading} tabIndex={-1}>Privacy policy</h1>
      <p className="privacy-date">For the public demo of Language AI. Last updated January 2, 2027.</p>
      <p>
        The demo has no accounts, ads or tracking across other sites. It never asks for your name or email. This is what
        it does use, and why.
      </p>

      <h2>Your network address</h2>
      <p>Your network (IP) address is used to stop one person or bot from using up the demo for everyone:</p>
      <ul>
        <li>
          <strong>Limiting visits and requests.</strong> A scrambled (hashed) form is kept in the server’s memory for
          about an hour.
        </li>
        <li>
          <strong>Limiting AI-graded quizzes.</strong> If you have a quiz graded, a scrambled form is saved with the
          number of quizzes graded that day. It is deleted the first time anyone uses AI grading on a later day.
        </li>
      </ul>
      <p>The demo doesn’t save the address itself. Fly.io and Cloudflare (below) see it when your browser connects to them.</p>

      <h2>Cookies and browser storage</h2>
      <ul>
        <li><strong>Visit cookie, 2 hours.</strong> Connects you to your own copy of the demo.</li>
        <li>
          <strong>Browser cookie, 48 hours.</strong> A random ID that counts your AI-graded quizzes. The server only saves
          it scrambled, and deletes it with your visit and the daily quiz counts.
        </li>
        <li>
          <strong>Browser storage.</strong> Keeps a study entry you haven’t saved and choices such as the voice. It stays
          on your device, and you can remove it by clearing this site’s data.
        </li>
      </ul>

      <h2>What you enter</h2>
      <p>
        Words, study notes and quiz answers are saved in your own copy of the demo, which other visitors can’t open. It is
        deleted when your visit ends, after 2 hours, or sooner if the server restarts.
      </p>
      <p>
        When a quiz asks you to write a sentence, the question and your answer are sent to Anthropic’s Claude for grading.
        Your network address and cookies are not sent with them. Please leave out anything personal.
      </p>

      <h2>Daily totals</h2>
      <p>
        To see whether the demo is useful, we keep the number of visits and quizzes each day, and how often the quiz
        limit was reached. These totals say nothing about any one visitor.
      </p>

      <h2>Companies that help run the demo</h2>
      <ul>
        <li><strong>Fly.io</strong> hosts it, so all traffic passes through its servers. <a href="https://fly.io/legal/privacy-policy/" target="_blank" rel="noreferrer">Fly.io’s privacy policy</a></li>
        <li><strong>Cloudflare Turnstile</strong> checks that you’re not a bot, using your network address and details about your browser. <a href="https://www.cloudflare.com/turnstile-privacy-policy/" target="_blank" rel="noreferrer">Turnstile’s privacy policy</a></li>
        <li><strong>Anthropic</strong> grades the sentences you write. <a href="https://www.anthropic.com/legal/privacy" target="_blank" rel="noreferrer">Anthropic’s privacy policy</a></li>
      </ul>
      <p>They may keep their own records, under their own policies.</p>

      <h2>Questions</h2>
      <p>
        Ask on <a href={`${REPO_URL}/issues`} target="_blank" rel="noreferrer">GitHub</a>. Issues there are public, so
        don’t include anything private.
      </p>
    </article>
  )
}

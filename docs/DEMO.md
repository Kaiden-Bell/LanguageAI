# The public demo

With `LANGUAGEAI_DEMO=1` the app needs no account. Every visitor gets their own copy of some sample study for two hours, and Claude grades the sentences they write. Self-hosted installs don't need any of this.

## Deploy to Fly.io

You need a [Fly](https://fly.io) account with `flyctl`, a Cloudflare account and a Claude API key.

1. **Claude key.** Make one only for the demo, in its own workspace with a low monthly spend limit. Check the grading first: [eval/grading](../eval/grading/README.md#grading-with-claude-the-public-demo).
2. **Turnstile.** In Cloudflare, add a Turnstile widget in *Managed* mode. Give it your domain, `<app>.fly.dev` or your own.
3. **Waitlist (optional).** Make a form and copy its `https://` link.
4. **`fly.toml`.** Fill in the lines marked `CHANGE ME`.
5. **Create the app and its secrets.** `secrets import` reads what you type, so the keys stay out of your shell history. End with Ctrl-D.

   ```bash
   fly apps create <app>
   fly secrets import --stage
   ANTHROPIC_API_KEY=...
   LANGUAGEAI_DEMO_TURNSTILE_SECRET=...
   ```
6. **Deploy.** The first deploy also creates the 1 GB volume. Never scale past one machine.

   ```bash
   fly deploy --ha=false
   ```

For your own domain, run `fly certs add <domain>` and add the domain to the Turnstile widget. If you put Cloudflare's proxy in front, `Fly-Client-IP` becomes Cloudflare's address and everyone shares one limit, so leave the DNS record on *DNS only*.

## Check it

- [ ] The log has no warning about a missing bot check or address header: `fly logs`.
- [ ] The start page works on a phone on mobile data, and in a private window.
- [ ] A written sentence comes back graded.
- [ ] The sixth quiz in a day leaves out the written sentence.
- [ ] The phone still gets graded quizzes after the computer has used all of its own.

## Limits

Set at the top of [`demo.py`](../src/backend/app/demo.py), except for the money.

| | |
| --- | --- |
| Visit | 2 hours, 6 MB, at most 200 at once |
| Quizzes graded by Claude | 5 a day per browser, 20 per network address |
| Claude spending | `LANGUAGEAI_DEMO_DAILY_USD` (0.50) and `LANGUAGEAI_DEMO_MONTHLY_USD` (4.00) |

Days are UTC. When a limit is reached, quizzes leave out the written sentence and the rest keeps working. A deploy ends every visit, so avoid busy hours.

## See how it's used

```bash
fly ssh console -C "sh -c 'cd /app/backend && python -m app.manage demo-stats'"
```

One line of totals a day: visits, visits that finished a quiz, quizzes, quizzes graded by Claude, and browsers that used all of theirs. Nothing about any visitor is kept. A visit is counted once it ends, so today's numbers run about two hours behind.

## Turn it off

`fly scale count 0` takes the site down. To stop only the spending, delete the API key: the demo carries on without AI grading.

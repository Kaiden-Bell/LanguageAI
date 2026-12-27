# Contributing to LanguageAI

Thanks for helping people practice the Spanish they encounter in everyday life. You can contribute by fixing a bug, improving the docs, or sharing a sentence the app graded incorrectly.

## Where to start

Check the [open issues](https://github.com/Kaiden-Bell/LanguageAI/issues) and [roadmap](docs/ROADMAP.md). For a larger change, open an issue first so we can discuss how it would help learners and how it fits into a self-hosted setup. Small fixes can go straight to a pull request.

## Report a problem

Include the app version or commit, how you ran it, the steps to reproduce the problem, and what you expected to happen. For model-dependent behavior, include the model name and version if known.

For a grading issue, include the prompt, your answer, the feedback you received, and why you think the answer should count. Mention regional usage when relevant. For example, if a quiz rejects “carro” in favor of “coche,” include the full sentence so we can check whether both fit.

Use fictional examples when sharing personal conversations. Remove passwords, tokens, and private details from logs and screenshots. The first-run logs can contain the owner sign-in. Keep recordings, databases, and .env files out of issues and commits.

## Set up a change

Fork the repository, then replace YOUR-USERNAME with your GitHub username.

```bash
git clone https://github.com/YOUR-USERNAME/LanguageAI.git
cd LanguageAI
git switch -c fix/quiz-feedback
```

Choose a branch name that describes your change. To run the full app, follow the [installation instructions](README.md#install) from the Docker Compose step onward. The speech service is optional unless you need to try speaking practice.

## Check your work

Start each block from the repository root. These examples use a macOS or Linux shell. Run the checks for the parts you changed.

### Backend

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

For changes to answer grading, see the [grading evaluation guide](eval/grading/README.md). Include an example that shows how the result changed.

### Frontend

```bash
cd src/frontend/spanish-ranked
npm ci
npm run lint
npm run build
```

Run `npm run dev` from the same directory to preview the interface. Try the affected flow with sample data. For example, if you change word logging, save a sentence and check how it appears in the notebook.

### Speech service

Use Python 3.12 for the speech dependencies.

```bash
cd src/speech
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## Open a pull request

Keep each pull request focused on one change. Add a regression test for a bug fix when practical. If you change setup steps or configuration, update the relevant docs.

Use this outline in your pull request.

- **Problem** — What did the learner or developer experience? Link the issue if there is one.
- **Change** — What works differently now? Include screenshots for visible changes.
- **Verification** — Which checks passed? What did you try manually, and what remains untested?
- **Impact** — Mention any new downloads, external requests, stored data, or migration steps. If data leaves the host, explain what gets sent and when.

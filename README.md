# Language AI (SpanishRanked)

A self-hosted Spanish study tracker. Log what you studied, and every word you log goes into a word bank: its meaning, the exact form you met (who and when), its full conjugation table and real example sentences. Then take short quizzes built from your own words, get feedback and XP, and watch your rank and streak. It runs on your machine: no account, no cloud AI, no telemetry. Word meanings and examples are looked up online (see [Online lookups](#online-lookups)).

**Status:** 1.1. [CHANGELOG.md](CHANGELOG.md) says what is in it, and [ROADMAP.md](docs/ROADMAP.md) says what comes next (1.2: a self-hosted Spanish voice). [MVP_DESIGN.md](docs/MVP_DESIGN.md) records the Level 1 design.

## What you need

- Docker with Compose v2.
- About **15 GB of disk**: the images are about 10 GB (the `ollama/ollama` image alone is 8.5 GB, LanguageTool 1.2 GB, the app 0.3 GB) plus the 4.7 GB `qwen2.5:7b` model. Measured on the development host.
- About **8 GB of free RAM** while a quiz is being graded. This is an estimate (the 4.7 GB model plus overhead), not a measurement; at idle the three containers use under 1 GB together (LanguageTool ~650 MB, the rest small).
- No GPU is required. Without one, expect roughly **12 s per graded answer** (about 40 s for a 3-question quiz) on an 8-core CPU.
- Internet is needed once, to pull images and the model. After that it is used only for word lookups, which you can turn off.

## Install

```bash
git clone <this repo> && cd SpanishRanked
cp .env.example .env          # optional: set your timezone and bind address
docker compose --profile ollama up -d --build
docker compose exec ollama ollama pull qwen2.5:7b    # one time, about 4.7 GB
docker compose logs languageai | grep "First run"
```

The last command prints the one-time sign-in for the account named `owner`. It is shown **once**, in the logs of the first start. Open <http://127.0.0.1:8000>, sign in, and you will be asked to choose a new password straight away.

If you already run Ollama on the host, skip `--profile ollama` and the `pull`, and set `LANGUAGEAI_OLLAMA_URL=http://host.docker.internal:11434` in `.env`.

### Speaking practice (optional)

Speaking questions need the speech service, a separate container behind its own profile:

```bash
docker compose --profile ollama --profile speech up -d --build
```

It runs on CPU and needs no internet after the build:
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) `small` hears what you said.
- [Silero VAD](https://github.com/snakers4/silero-vad) measures when you spoke and paused.
- [pronunciada](https://github.com/moglearn/pronunciada) scores each sound against the sentence.

The image is about 3 GB. Each recording takes about 2 s to score.

Then turn on **Speaking questions** in Settings and use the microphone check there.

**Browsers only allow the microphone on HTTPS or on localhost.** At <http://127.0.0.1:8000> it works. At a plain-http LAN or VPN address it does not: the app then leaves speaking questions out and says why. For a Tailscale address, `tailscale serve --bg 8000` gives the app an HTTPS name on your tailnet. Use `--https=8443` if something else already holds port 443. Then keep `LANGUAGEAI_BIND_ADDR=127.0.0.1`, which is where `tailscale serve` forwards to, and set `LANGUAGEAI_SECURE_COOKIES=1`.

## Using it

1. **+ Log**, on every screen but an open question, asks what you picked up. Type a Spanish word or phrase and press Enter, then add what it means (optional), a sentence of your own and where you came across it (also optional). Enter moves to the next line, and saves on the last one. Pasting `pan - bread` fills in both the word and its meaning. The activity and minutes start as Speaking, 20 minutes; change them in the box at the end. You can add up to five terms and three sentences. An unfinished entry is kept on your device until you save it, discard it or sign out.
2. **Notebook** keeps everything you logged. **By day** shows your sentences as you wrote them, and every word you keep is underlined: select one to open it. Golden words are ones you recalled the last time they came up in a review. **Hide translations** covers the meanings so you can test yourself without a quiz. **By word** lists the same words with their meaning and your newest sentence. One search covers both, with or without accents. A word's page starts with your sentences, then shows what the form you met means, its conjugation table, examples and your history with it, and you can add your own translation.
3. Point at an entry in the Notebook to **Edit** its words, sentences, meanings or source, or to **Delete** one logged by mistake (on a touch screen, Delete is inside Edit): its XP is taken back, and words that only it added leave the word bank. Quiz results stay.
4. **Quiz** draws from the whole word bank by default. Choose the last 7, 14 or 30 days under **Study period** to practise words you logged during that time first. Logging a new form of a familiar verb brings it back into that period. Older words fill any gaps.

   A mixed quiz asks five questions by default and can include
   - meanings
   - who and when (which person and tense a form is)
   - conjugating
   - filling the gap in a real sentence
   - putting words in order
   - listening, through your browser's voice
   - reading a sentence aloud, when speaking is on (see [Speaking practice](#speaking-practice-optional))
   - one free sentence

   Most are checked instantly. Words you miss come back sooner (Leitner boxes). You can also practise one skill, or do "Sentence practice", where the local model grades free sentences.

   In a **Speaking** question you record yourself reading a real sentence. You see each word marked clear, close or try again, and you can tap a word to see its sounds. You also see what was heard, and your pace and pauses. The word you are practising decides the result.

   The recording is analysed and thrown away: only the scores are kept. **Can't speak now** skips the question without scoring it.
5. **Today**, the home screen, opens on the first question of a short **warm-up**, whenever possible one of your own sentences with a word missing. Answer it there and carry on. The first warm-up each day earns a little XP, and one you leave unfinished waits for you until midnight. Your rank and streak are the line at the bottom.

   Choose that line to open **Progress**: your rank first, then XP earned, logged study time, session count and average session length. Compare daily totals for the last 7 or 30 days, or select **All time** for monthly totals. Hover over a chart, tap it or focus it and use the arrow keys to see exact values on both charts. Rank milestones always cover your full history. Study time uses only the minutes you log. The skill profile there scores Reading, Listening, Writing and Speaking separately, from your own answers.

6. **Boss battles.** When you have the XP for the next rank, its boss battle opens: a stage each for listening, reading, grammar and writing. Win it to take the rank. Lose, and your missed words go back into review; you can try again after a short rest.

7. **Settings** covers:
   - quiz and warm-up length
   - listening questions on or off
   - speaking questions on or off, with a microphone check
   - the Spanish voice and speed on this device
   - reduced motion
   - signing out, here or on other devices, and changing your password
   - API keys for scripts and assistants
   - resetting all your data, which needs your password and typing RESET; your account and settings stay
If you have not logged anything yet, the app asks for a study session instead of making up a quiz.

## When something is down

The app keeps working when the helpers are not available (see [MVP_DESIGN.md](docs/MVP_DESIGN.md) §5):

| Down | What you see |
| --- | --- |
| LanguageTool | Grading continues without grammar hints, and you are told. |
| The model (Ollama) | Quizzes and warm-ups still work, without the free-sentence question. Sentence practice and boss battles say they are unavailable. If it goes down while grading a sentence, your answers are saved and you can retry. No XP is paid until grading succeeds. |
| The speech service | Quizzes leave out speaking questions. If it goes down mid-quiz, the question stays open: record again, or skip it. |

## Configuration

Set these in `.env` (see [.env.example](.env.example)).

| Variable | Default | Meaning |
| --- | --- | --- |
| `LANGUAGEAI_BIND_ADDR` | `127.0.0.1` | Address the UI is published on. |
| `LANGUAGEAI_TIMEZONE` | `UTC` | Where a day ends, for streaks and daily caps. |
| `LANGUAGEAI_SECURE_COOKIES` | `0` | `1` when the app is served over HTTPS. |
| `LANGUAGEAI_OLLAMA_URL` | `http://ollama:11434` | Model server. |
| `LANGUAGEAI_LANGUAGETOOL_URL` | `http://languagetool:8010` | Grammar checker. |
| `LANGUAGEAI_MODEL` | `qwen2.5:7b` | Model name in Ollama. |
| `LANGUAGEAI_SPEECH_URL` | `http://speech:8020` | Speech service (profile `speech`). |
| `SPEECH_THREADS` / `SPEECH_CPUS` | `4` | CPU threads and cores for the speech service. |
| `LANGUAGEAI_ONLINE_LOOKUPS` | `1` | Look up word meanings and examples online. `0` turns it off. |
| `LANGUAGEAI_LOOKUP_CONTACT` | empty | Your URL or email, added to the User-Agent of lookups as Wikimedia asks. Optional. |

Also available to the app but not wired through compose: `LANGUAGEAI_SESSION_TTL_HOURS` (default 168), `LANGUAGEAI_LANGUAGETOOL_TIMEOUT` (3 s), `LANGUAGEAI_MODEL_TIMEOUT` (120 s) and `LANGUAGEAI_SPEECH_TIMEOUT` (30 s). A different Whisper model is a rebuild: `docker compose build --build-arg WHISPER_MODEL=medium speech`.

## Online lookups

When you log a term, the app looks it up in [Wiktionary](https://en.wiktionary.org) (meanings), [Tatoeba](https://tatoeba.org) (example sentences) and, for whole phrases, [MyMemory](https://mymemory.translated.net) (machine translation). Only the Spanish word or phrase is sent. Every result is cached in your database, so each word is fetched once.

Conjugations and grammar analysis never go online: the verb tables (about 9,700 verbs, generated with [verbecc](https://github.com/bretttolbert/verbecc)) are built into the image.

If the lookups are off or unreachable, everything still works: an entry shows that its meaning is missing, and you can type your own translation.

## Security notes

- The UI is published on `127.0.0.1` by default. Only widen it to a private network or VPN, and put HTTPS in front of it (and set `LANGUAGEAI_SECURE_COOKIES=1`) if you reach it over anything you do not fully trust. Do not expose it to the public internet.
- There is no default password. The first-run password is random and must be changed on first sign-in.
- **Forgot your password?** Issue a new one-time password, sign out all devices and revoke all API keys:

  ```bash
  docker compose exec -w /app/backend languageai python -m app.manage reset-owner-password
  ```

## Your data and backups

Everything is in the `languageai-data` volume (`/data/languageai.db`); models are in `ollama-models`. Recreating or rebuilding containers keeps both. `docker compose down -v` **deletes them**.

Take a consistent backup while the app is running (a plain file copy can miss the write-ahead log):

```bash
docker compose exec languageai python -c "
import sqlite3
src = sqlite3.connect('/data/languageai.db'); dst = sqlite3.connect('/tmp/backup.db')
src.backup(dst); dst.close()"
docker compose cp languageai:/tmp/backup.db ./languageai-backup.db
```

## Licence

- **The code** is licensed under the [GNU Affero General Public License v3.0](LICENSE). If you run a modified version for other people over a network, you must offer them its source.
- **The verb tables** (`verbs.db`) are generated at build time from [verbecc](https://github.com/bretttolbert/verbecc) (LGPL-3.0). verbecc itself is not shipped in the image.
- **Looked-up meanings and examples** keep their sources' terms: Wiktionary (CC BY-SA 4.0), Tatoeba (CC BY 2.0 FR) and MyMemory. Each word page credits them.
- **The scene photos** keep their own licences. Each is credited in its caption.

## API

Scripts and assistants on your machine can add words and log study sessions with a key from **Settings > API keys**. See [docs/API.md](docs/API.md). To save a daily ChatGPT conversation as study, see [docs/DAILY_CHECK.md](docs/DAILY_CHECK.md).

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                      # backend tests
# Speech service tests: Python 3.12 (CTranslate2 and onnxruntime wheels)
cd src/speech && python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest
cd src/frontend/spanish-ranked && npm ci && npm run dev
```

Grading quality is measured with `eval/grading/run_grading_eval.py`; see [eval/grading/README.md](eval/grading/README.md). The roadmap is in [docs/ROADMAP.md](docs/ROADMAP.md); ideas and planned work are tracked in [GitHub issues](https://github.com/Kaiden-Bell/LanguageAI/issues).

## Known limitations

- Free-sentence grading by the model is not perfectly repeatable: in testing, about 1 answer in 74 was paid XP it should not have been. Rank is an activity rank, not a proficiency claim.
- Grading free sentences is slow on CPU-only hosts (see above). It runs in the background, so you can keep using the app meanwhile.
- One owner account only. A saved study session keeps its date, activity and minutes; its words, sentences, meanings and source can be edited.
- Listening questions need a Spanish voice in your browser. A self-hosted voice is planned for 1.2.
- Speaking is assessed by reading aloud only, so far. Its scoring thresholds are a first guess, to be tuned on real recordings. Spoken free answers are planned (see [ROADMAP.md](docs/ROADMAP.md)).

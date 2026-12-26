# Roadmap: from study log to study tool

> **Status:** Released as **1.0.0** (Nov 15, 2026); see [CHANGELOG.md](../CHANGELOG.md). Phases 0–5 built (Nov 12, 2026). Since 1.0: speaking practice (reading aloud), simpler self-directed study logging, quiz study periods and personal analytics. Guided study was retired (Dec 2026). Provisional numbers (XP, thresholds, cooldown) are marked in `rules.py`.
> **Last updated:** December 22, 2026
> **Backlog:** ideas and planned work live in [GitHub issues](https://github.com/Kaiden-Bell/LanguageAI/issues), not in this file.
> **Replaces:** `LANGUAGE_AI_PRODUCT_ROADMAP.md` and `LEVEL2_RECAP_REVIEW_PLAN.md`. `MVP_DESIGN.md` remains the record of Level 1.

## Why this changed

After a week of daily use, the owner found that the Level 1 app didn't help them improve:

- **Every quiz had the same format.** The model was told to "write one Spanish sentence using these terms", whatever the term was. A phrase taken from a song became "Use *[the whole phrase]* in a sentence".
- **Quizzes were slow and depended on the model.** Writing a quiz took one model call. Grading took one or two calls per answer, about 40 s for three questions on CPU. With the model down, there were no quizzes at all.
- **Words were never analysed.** `extrañan` was stored as the string "extrañan", with no infinitive, conjugation, translation or examples.
- **There was no reason to come back.** The app had no recap, no warm-up and no word bank.
- **The skill profile measured nothing.** Every piece of evidence was recorded as WRITING, so it couldn't tell reading from listening from writing.

## Decisions

| Area | Decision |
| --- | --- |
| Role of the AI model | It grades free writing only. Code builds and grades every other question type, instantly. |
| Word data | Hybrid. Lemmas and conjugations come from local data; meanings and examples from free web APIs, cached in SQLite. |
| Offline | No longer a goal. Online lookups are on by default, and the app still works when they fail. |
| Boss battles | They gate rank-ups. Ranks the learner already holds when bosses ship are kept. |
| Delivery | Five phases, each shippable on its own. |

## Phase 0: findings (dependency spike, Nov 12, 2026)

- **spaCy was dropped.** Its small Spanish model (`es_core_news_sm`, GPL-3.0) lemmatised `extrañan` correctly but failed on short sentences:
  - `extrañamos` came out as "extrañir" and `extrañaste` as "extrañastar"
  - `extrañé` was tagged as an adjective
  - `hablaríamos` was left as its own lemma

  It would also add about 300 MB of packages and a GPL dependency.
- **verbecc 2.1.0 (LGPL-3.0) is used at build time only.** `scripts/build_verb_data.py` turns it into `verbs.db`:
  - 9,689 verbs and every simple-tense form
  - built in about 48 s, about 30 MB
  - exact lookups, irregular verbs included: `fui` → ir/ser, `dijeron` → decir, `hablaríamos` → hablar
  - the runtime image needs neither verbecc nor scikit-learn
- **Wiktionary REST** (`/api/rest_v1/page/definition/{word}`, `es` section; CC BY-SA 4.0):
  - gives English glosses, example sentences with translations, and `form-of-definition-link` markers (maletas → maleta)
  - **Wikimedia refuses library traffic (HTTP 403) unless the User-Agent is policy-style**: `name/version (contact) library/version`. `LANGUAGEAI_LOOKUP_CONTACT` lets the self-hoster add their own URL or email; nothing personal is sent by default.
- **Tatoeba** (`api.tatoeba.org/unstable/sentences?lang=spa&q=…&trans:lang=eng&sort=words`; CC BY 2.0 FR):
  - The search is stemmed, so `extrañar` also returns `extraño` = "strange".
  - Results are therefore filtered: the sentence must contain a form of the verb, and the English must contain the gloss.
- **MyMemory** (`api.mymemory.translated.net/get`) translates phrases, which dictionaries don't list. Its output is labelled as machine translation.
- **Licences.** The code is AGPL-3.0 (decided for 1.0, Nov 15, 2026). Attribution for Wiktionary, Tatoeba, MyMemory and verbecc is shown on every word page.

## Phase 1: Word bank (built)

Every logged term becomes a word-bank entry.

- **A word** is filed under its dictionary form, so `extrañan` and `extraño` are both filed under extrañar.
- **A phrase** keeps its own entry and links its content words. `te extrañan mucho` links extrañar and mucho; te is grammar context, not a word to learn.

Each entry shows:

- its meaning
- the form you met, with who and when: *ellos / ellas / ustedes · present: they / you all, now*
- the full conjugation table, with the forms you've met highlighted
- example sentences and your own sentences
- the sessions it came from
- your quiz results
- your own translation, if you add one

**Where the code is:**

- `app/lexicon/`, which holds:

  | File | Role |
  | --- | --- |
  | `analyze.py` | Local analysis |
  | `verbs.py` | Verb tables |
  | `everyday.py` | Everyday words that are also verb forms (*tarde*, *trabajo*), and when to read them as the word itself |
  | `sources.py` | Web APIs |
  | `cache.py` | Lookup cache |
  | `enrich.py` | Background worker |
  | `bank.py` | Entries |

- `routes/bank.py`
- migration V5 in `db.py`
- `WordBank.tsx`
- the lookup chip under each term in `NewSession.tsx`

**How it behaves:**

- Analysis is local and takes under 1 ms.
- Dictionary lookups run on a background worker after a session is saved.
- An entry that hasn't been looked up yet says so. Its conjugation table still shows, because it is local.
- Terms logged before the word bank existed are added at startup.
- A word-bank failure never loses a study session: it runs in a savepoint.

**What you type is parsed first** (`lexicon/parse.py`, added Nov 12, 2026, after real use):

- A label like `phrase:` or `word:` is dropped.
- English after a separator (`-`, `=`, `—`, `|`, or a trailing `(…)`) becomes your own translation:
  - for a phrase, of the phrase
  - for a word, of the form you met
- English words never become entries, and an English-only term adds nothing. The study form warns you when that happens.
- Each multi-word term in the study form has a "Keep as a phrase" toggle. Turn it off to save only the words.
- The Words page has two tabs, Words and Phrases.
- A phrase page reads the phrase word by word: each word's dictionary form and meaning, plus who and when for verbs, with links to the word pages.
- **Repair of older data:** migration V8 schedules a one-time re-read of every logged term (`bank.reparse_all`). It removes entries made from labels and English words, keeps practice history, and runs once at startup.

**Known limits:**

- A single word that is both a verb form and a noun (`casa`, `extraño`) is filed as the verb. Inside a phrase, `la casa` is corrected to the noun once Wiktionary confirms the noun exists.
- Enclitic forms are recognised for infinitives, gerunds and commands only.

## Phase 2: Question engine (built)

Quizzes are built from the whole word bank, scheduled with Leitner boxes (1/2/4/8/16/32 days). Each question type is tagged with a skill:

| Type | Skill | Graded by |
| --- | --- | --- |
| Meaning (multiple choice), both directions | Reading | code |
| "*extrañan*: who and when?" (multiple choice or true/false) | Reading (grammar) | code |
| Conjugate "extrañar · nosotros · preterite" | Writing (grammar) | code; an accent-only error counts as partly right |
| Fill in the blank (cloze) from a real sentence | Reading / Writing | code |
| Sentence meaning, multiple choice and true/false | Reading | code |
| Put the phrase in order | Writing (grammar) | code |
| Hear it and pick it; dictation (browser text-to-speech) | Listening | code |
| Free sentence (single words only, never a phrase) | Writing | model |

- A quiz has 5 items, with at most one item graded by the model. When the model is down, the quiz is built without that item.
- Items are answered one at a time with instant feedback.
- Migration V6 adds an `item_type` and modality to each item, and rebuilds `xp_events` so it also allows `WARMUP` and `BOSS` sources.

**How it behaves:**

- A quiz can focus on one skill: Mixed, Vocabulary, Grammar, Reading, Listening or Writing. "Sentence practice" is the Level 1 quiz, every item a free sentence graded by the model.
- Quizzes never pad: each entry gets at most one question, so a small bank gives a shorter quiz.
- The answer key stays on the server until the item is answered.
- Code-checked items use the same feedback shape as the model grader, so submit, retry and finalize didn't change.
- Evidence now records the real modality of each item.
- Listening uses the browser's own text-to-speech. Without a Spanish voice, the client asks for no listening questions.

**Where the code is:** `app/practice/`, which holds:

| File | Role |
| --- | --- |
| `context.py` | Entry data |
| `select.py` | Selection and Leitner boxes |
| `templates.py` | Question builders |
| `compose.py` | Composing a quiz |
| `check.py` | Code checking |
| `answer.py` | Answers one at a time |

The endpoint is `POST /api/assessments/{id}/answers`.

## Phase 3: Daily recap and warm-up (built)

- **`POST /api/today`** is what the home screen opens on: today's warm-up, a prompt to save a first word, or the finished day. It replaced the recap card and its endpoint.
- **The warm-up** is offered on the first visit of a day:
  - it opens on a sentence the learner saved, when there is one
  - an unfinished one is carried on with the same day
  - 5 items or as many as the word bank allows, down to one, built by code only, so it works when the model is down
  - only the first warm-up of the day pays XP, under its own daily cap
  - it counts toward the streak

## Phase 4: Skill tracker (built)

- Reading, Listening, Writing and Speaking are each scored from their own evidence:
  - a recency-weighted mean of the last 30 answers
  - "Not yet assessed" below 8 answers
- Vocabulary and Grammar show your weakest words and tenses.
- Speaking was "Not yet assessed" until the speaking module (below) gave it questions. No CEFR level is claimed.

## Phase 5: Boss battles (built)

- Reaching a rank's XP unlocks its boss, and passing the boss grants the rank.
- **Stages:** Listening, Reading, Grammar, and Writing (a scenario graded by the model).
- **To pass:** at least 60% in every stage and at least 70% overall.
- **Failing:**
  - starts a 6 h cooldown
  - makes the missed words due right away
- All three numbers above are provisional.
- Ranks held when the migration runs are grandfathered.
- Each stage uses different words where possible.
- The writing stage is a small real-life scenario and needs the model, so with the model down the battle can't start.
- Without a Spanish voice, the listening stage is skipped and the result says so.
- **Where the code is:**
  - `app/practice/boss.py`
  - `routes/boss.py`
  - migration V7 (`boss_attempts`, `boss_passes`)
  - `Boss.tsx`
- `GET /api/progress` reports the rank held, not the rank reached by XP.

## Guided study (retired, Dec 2026)

Built Nov 13, 2026: an optional, research-ordered path of 48 units, each pairing a lesson from a content pack (*¡Chévere!*, CC BY 4.0) with unit practice built from the learner's own words. Lesson audio (Nov 15, 2026) let each Spanish line of a lesson be heard in the browser voice.

**Retired.** The interface went first ([#16](https://github.com/Kaiden-Bell/LanguageAI/pull/16)); the lessons, curriculum and unit quizzes followed.

- Past guided sessions keep their data and still show in History as "Guided study". Migration V10's `unit_id` columns stay, so no migration is needed.
- New sessions are self-study only.
- The code and lessons can be restored from the [`v1.0.0` tag](https://github.com/Kaiden-Bell/LanguageAI/tree/v1.0.0).
- The design, the reasoning behind the unit order and the content-pack format are kept in [GUIDED_STUDY.md at 1.0.0](https://github.com/Kaiden-Bell/LanguageAI/blob/v1.0.0/docs/GUIDED_STUDY.md).

## Not built yet

Items link their issue where one exists; see the [issue list](https://github.com/Kaiden-Bell/LanguageAI/issues) for the rest.

- Speaking beyond reading aloud: see "Speaking module" below.
- Server-side text-to-speech ([#2](https://github.com/Kaiden-Bell/LanguageAI/issues/2)): planned for 1.1, see below.
- Picking the reading (verb vs noun) of an ambiguous single word from the Words page ([#6](https://github.com/Kaiden-Bell/LanguageAI/issues/6)).

## Deleting a study session (built, Nov 13, 2026)

Decision (owner): **a deleted session's XP is taken back.**

**What a delete removes:**

- the session, with its terms and sentences
- its `xp_events` row, so total XP, that day's cap and the streak recalculate
- the word-bank entries that only it had added, including phrases and their words

**What it keeps:**

- Quiz, warm-up and boss results, with their XP, because they were earned by answering.
- Ranks won in a boss battle. A held rank no longer needs its XP threshold, so a delete can't take back a battle.

Deleting and then logging the same session again can't earn its XP twice. The endpoint is `DELETE /api/study-sessions/{id}`; the History page asks for confirmation inline.

## Daily-habit features (built, Nov 14, 2026)

**Adding words by hand.** Words → Add words takes one word or phrase per line, written the way a study term is (`quieres`, `te extraño - I miss you`).
- Each line goes through the same parsing and lemmatising as a session term, so `quieres` joins `querer`. An article plus a noun (`la maleta`) becomes the word, not a phrase.
- Entries link to a `MANUAL` concept that no session owns, so deleting a session never removes them. They start as new words (due now) and pay no XP.
- Meanings, examples and conjugations come from the existing background lookups.
- A hand-added entry no session has logged can be removed: `POST /api/bank`, `DELETE /api/bank/{id}`.

**One entry per dictionary form.** Search accepts any form: a one-word query that is any conjugation of a verb in the bank finds that verb, and the result says which form matched (`matched_form`). Opening it scrolls to that form and flashes it, in the forms list and in the conjugation table. Each form lists the sentences, yours first, that use it.

**Background grading.** A quiz with free sentences comes back at once and the model grades it on a worker thread (`assessment/worker.py`).
- Queued means `SUBMITTED` with no `grading_error`. Quizzes still queued at startup are graded after a restart.
- Code-checked quizzes still grade inside the request.
- The app shell polls `GET /api/assessments/activity` while anything is grading, shows "Grading" on the Quiz nav item and a toast when a quiz is done.
- The Quiz page lists recent quizzes.
- `LANGUAGEAI_BACKGROUND_GRADING=0` grades synchronously, as before.

**Progress recap.** A graded quiz reports what it changed, all derived and none stored, so an old quiz shows what it did then:
- XP before and after within the rank band
- before and after for each skill it touched
- a rank won in a boss battle

**Themes.** One per rank, each a palette plus the banner scene it is named after (`app/themes.py`, tokens in `index.css`).
- A theme is unlocked by the held rank (boss passed or grandfathered).
- The server refuses a locked theme and falls back to the default if the rank is lost (Reset all data).

## Next: 1.1, a self-hosted Spanish voice

For browsers with no Spanish voice. It would serve listening questions.

- **Engine.** [Piper](https://github.com/OHF-Voice/piper1-gpl) runs in an optional `piper` compose profile, as its own container like Ollama. The engine is GPL-3.0, and the old MIT `rhasspy/piper` repo is archived.
- **Voice.** `es_ES-davefx-medium` (CC0, about 60 MB). The other Spanish voices on file:
  - `es_MX-ald-medium` (Unlicense)
  - `es_MX-claude-high` (Apache-2.0)
  - `es_ES-sharvard-medium` (CC BY 3.0)
  - `es_AR-daniela-high` (CC BY-SA 4.0)
- **Backend.**
  - Add `LANGUAGEAI_TTS_URL`.
  - Add `GET /api/tts?text=…`, signed-in only and length-capped. It caches the audio under `<data dir>/tts/`, keyed by a hash of the voice and text.
  - It returns 503 when Piper is down, so the app degrades the way it does without the model.
- **Frontend.** `speech.ts` gains a server source, used when the browser has no Spanish voice or when the learner picks it in Settings. With it, listening questions work in every browser.

## Later: scenario bosses

Higher bosses will test how you handle a situation, from ordering in a café to giving a speech, more than which words you know. The design, the decisions and the build order are in [SCENARIO_BOSSES.md](SCENARIO_BOSSES.md).

Ranks need permanent ids ([#55](https://github.com/Kaiden-Bell/LanguageAI/issues/55)) before any of them is renamed or added, because boss wins are stored by rank name.

## Speaking module, slice 1: read aloud (built)

The learner reads a real example sentence aloud. The sentence is known, so every sound can be checked against it.

- **Speech service.** It lives in `src/speech` and runs in the optional `speech` compose profile. It needs CPU only, no PyTorch, and works offline: the models are baked into the image. `POST /v1/analyze` takes the recording and the expected sentence and runs three models:
  - **faster-whisper `small` int8** hears what was said. It gets no prompt with the expected text, which would hide misreadings.
  - **Silero VAD**, the ONNX copy bundled with faster-whisper, gives the speech segments. `metrics.py` turns them into onset, speech time, long pauses (≥ 700 ms) and words a minute.
  - **pronunciada** scores every sound and word against the sentence, as a calibrated probability.
  - The ZIPA phone model writes the Spanish tap and trill the other way round. The service swaps them back for display, so the trill in *perro* shows as /r/.
- **Scoring rules** (`practice/speaking.py`):
  - The practised word decides the outcome:
    - HIT: probability ≥ 0.8, and ≥ 80 % of the sentence's words heard in order
    - PARTIAL: probability ≥ 0.5, and ≥ 50 % of the words heard
    - MISS: anything lower
  - Skipping the practised word is a MISS.
  - Fluency is measured and shown, never counted: there are no data yet to set fair thresholds from.
  - Feedback is deterministic. It names a skipped word and the weakest sound in the weakest word. When the words were wrong, it says what was heard.
- **No speech, or too quiet:** 422, and the question stays open. **Service down:** 503, and the question stays open. **Can't speak now** skips the question, with no evidence and no schedule change.
- **Storage.** Migration V11 adds `speech_attempts`: transcript, scores, timing, and words and sounds as JSON, one row per scored recording. Audio is never stored. Evidence is written as `modality = 'SPEAKING'`, so the Leitner schedule, XP and the skill profile work unchanged.
- **Where it shows up.**
  - Settings › Speaking questions (off by default), with a microphone check.
  - A Speaking quiz focus. Mixed quizzes include reading aloud once speaking is on.
  - Warm-ups and boss battles never ask to speak, for now.
- Browsers allow the microphone only on HTTPS or localhost. Elsewhere the client says so and asks for no speaking questions.

### Next for speaking

1. **Listen and repeat.** The same scoring, with the text hidden and the voice played first.
2. **Spoken free answers.** The spoken version of WRITE:
   - The transcript goes through the existing grading queue (LanguageTool, then the model), with the speech timing in the prompt.
   - pronunciada scores it against the transcript.
3. **Adaptive sound practice.**
   - Collect weak sounds from `speech_attempts.phones_json`.
   - Prefer sentences that contain them.
   - Show "sounds to work on" in the recap.
4. Tune the thresholds on real `speech_attempts` data, with an eval set like `eval/grading/`.

## Self-directed study (built, Dec 2026)

Logging was simplified, and quizzes can focus on recent study ([#16](https://github.com/Kaiden-Bell/LanguageAI/pull/16)).

- The study form opens with Speaking selected and asks for one word or phrase and one sentence. Learners can add up to five terms and three sentences.
- **Study period.** A quiz can prioritise entries logged in the last 7, 14 or 30 days, using each entry's most recent logged encounter. Older review words fill any remaining places. All time stays the default.

## Personal analytics (built, Dec 2026)

The Dashboard links to an Analytics page ([#17](https://github.com/Kaiden-Bell/LanguageAI/pull/17)). `GET /api/progress/analytics?period=7d|30d|all` is read-only and needs no migration.

- **Totals:** XP earned, minutes logged, session count and average session length.
- **Trends:** daily bars for 7 or 30 days, monthly bars for all time. Both charts share a selected date and work by pointer, touch and keyboard.
- **Days:** XP is placed on the local day stored with each award, and a session goes on the same day as its award, so both charts agree after a timezone change.
- **Rank history:** lifetime milestones with recorded promotion dates. Grandfathered ranks show no date, because their pass records the migration time.
- Study time counts only the minutes learners log. The app never tracks time spent browsing.

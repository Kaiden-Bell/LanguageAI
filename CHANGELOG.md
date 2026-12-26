# Changelog

## 1.1.0 (2026-12-26)

A redesign of every screen, speaking practice, and a way to log study from outside the app.

**Upgrading from 1.0.0:** back up the database first ([README](README.md#your-data-and-backups)). The database is upgraded at the first start, and there is no way back down. Your sessions, XP, ranks and practice history are kept.

### New

- **Speaking practice.** Read a sentence aloud and see how each word and sound came out, with your pace and pauses. An optional speech service scores it on your own machine, and recordings are never kept. Off by default.
- **API for scripts and assistants.** Add words, log study sessions and read your study totals with a key from Settings. See [docs/API.md](docs/API.md).
- **Daily check.** Turn a Spanish conversation with ChatGPT into a study session, with an iPhone Shortcut or a computer script. See [docs/DAILY_CHECK.md](docs/DAILY_CHECK.md).
- **Progress.** XP, study time and sessions over 7 days, 30 days or all time, with your rank history.
- **Study periods.** A quiz can put the words from your last 7, 14 or 30 days first.

### Redesigned

- **Navigation.** A slim bar with Today, Quiz, Notebook, + Log and Settings, at the bottom on phones.
- **Today** opens on the first question of the day. The photo follows your own time of day and brightens as you answer.
- **Questions and results** fill the screen, with one page per answer and tips for what you missed.
- **Logging** starts as a single line. An unfinished entry is kept on your device.
- **Notebook** replaces History and Words.
  - Correct a saved entry, including a misspelled word, which keeps its practice history.
  - Hide translations to test yourself.
  - See which verb forms are irregular.
- **A logo and app icon**, a first photo for Salamanca, and new ones for Granada and Sevilla.

### Better at reading Spanish

- Hundreds of everyday words, such as *tarde*, *agua* and *amigo*, are no longer read as verbs.
- Common verb forms are filed under the everyday verb: *eres* under *ser*, *salgo* under *salir*.
- *fue*, *fui* and *fuera* are read as *ser* or *ir* from your meaning and the words around them.
- Words you had already logged are filed again the same way, with their practice history.
- A quiz no longer asks about a phrase and a word inside it, or offers a second right answer as a wrong option.

### Removed

- **Guided study**, with its 48 lessons and lesson audio. Past guided sessions stay in your Notebook. The lessons can still be found at the [`v1.0.0` tag](https://github.com/Kaiden-Bell/LanguageAI/tree/v1.0.0).

### Known limits

- Listening questions still need a Spanish voice in your browser. A self-hosted voice has moved to 1.2 ([#2](https://github.com/Kaiden-Bell/LanguageAI/issues/2)).
- Some verb forms are still misread, such as *vete* and *no cuadra* ([#50](https://github.com/Kaiden-Bell/LanguageAI/issues/50)).
- The scoring for speaking is a first guess, to be tuned on real recordings ([#39](https://github.com/Kaiden-Bell/LanguageAI/issues/39)).

## 1.0.0 (2026-11-15)

The first release. Everything below is new since the Level 1 prototype. Design notes: [docs/ROADMAP.md](docs/ROADMAP.md), [docs/GUIDED_STUDY.md](https://github.com/Kaiden-Bell/LanguageAI/blob/v1.0.0/docs/GUIDED_STUDY.md) and [docs/MVP_DESIGN.md](docs/MVP_DESIGN.md).

### Study

- **Study log.** Record what you studied: duration, activity, context, the words you met and sentences you wrote. XP, daily caps, streaks and ranks.
- **Word bank.** Every logged term is filed under its dictionary form, with:
  - its meaning
  - who and when for the form you met
  - the full conjugation table (about 9,700 verbs, built in)
  - example sentences
  - your own translation
  - your history with it

  Phrases keep their own entries. You can also add words by hand, search by any conjugated form, and delete a session logged by mistake.
- **Guided study.** An optional path of 48 units, from greetings to the subjunctive. Lessons come from *¡Chévere!* (CC BY 4.0), and you can add your own content packs. Each unit has a form to log it and a quiz on its words and tenses.
- **Lesson audio.** Each Spanish line of a lesson can be heard in the browser's Spanish voice. Select any text and press **Hear** to listen to it.

### Practice

- **Quizzes built from your words**, scheduled with Leitner boxes. There are eight question types, most checked instantly by code:
  - meaning
  - who and when
  - conjugation
  - cloze
  - sentence meaning
  - word order
  - listening
  - a free sentence graded by the local model

  You can focus on one skill or do Sentence practice.
- **Background grading.** A quiz with free sentences comes back at once and is graded on a worker. A toast tells you when it's done.
- **Daily recap and warm-up.** "Since last time", plus a 5-question warm-up that works without the model.
- **Skill profile.** Reading, Listening and Writing are each scored from their own answers. Vocabulary and Grammar show your weakest words and tenses.
- **Boss battles.** Each rank-up needs a boss win, with four stages: listening, reading, grammar and writing.
- **Progress recap.** After every quiz: XP, skills and rank, before and after.

### App

- **Themes.** One theme per rank, unlocked by the rank you hold.
- **Settings:**
  - quiz length
  - listening questions
  - Spanish voice and speed on each device
  - reduced motion
  - password
  - reset all data
- **Self-hosted with Docker Compose**: the app, LanguageTool and Ollama (optional). It keeps working when LanguageTool or the model is down.
- **Pinned sidecar images:** `erikvl87/languagetool:6.8` and `ollama/ollama:0.40.14`.
- **Licence:** the code is licensed under the GNU AGPL-3.0. The lesson content keeps its own CC licences.

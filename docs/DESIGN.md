# Design: Alhambra Dusk

The Language AI frontend (`src/frontend/spanish-ranked/`) uses the **Alhambra Dusk** direction: a quiet study sanctuary. A daily Spanish scene frames a few modules and nothing else. It is deliberately not a metric-tile SaaS dashboard.

Source of truth is the shipped CSS: `src/index.css` (tokens, base, controls) and `src/App.css` (shell, scene, views). This file records the system; if they disagree, fix this file.

## Tokens

Dark only (`color-scheme: dark`). There is no light theme.

| Token | Value | Use |
|---|---|---|
| `--bg` | `#11140f` | Page background (green-black) |
| `--bar-bg` | `#0e110c` | The navigation bar |
| `--surface` | `#181c14` | Cards and panels (at 86% with `backdrop-filter: blur(10px)`) |
| `--field` | `#151911` | Inputs |
| `--ink` / `--ink-2` / `--ink-3` | `#ece6d6` / `#bdb9a8` / `#8f8d7e` | Text: primary, secondary, captions. `--ink-3` on `--bg` is about 5.4:1 contrast, which passes AA. |
| `--accent` / `--accent-hover` / `--accent-ink` | `#a9ae6e` / `#bcc17f` / `#12150e` | Olive: primary buttons, bar fills, focus ring |
| `--line` / `--line-strong` | bone at 12% / 28% | Hairlines and control borders |
| `--lamp` | `#f0be68` (Sevilla: `#ffe2ae`) | Spanish the learner recalled (also lit words in the Notebook), and scores that went up on the results page. Never for controls |
| `--good` / `--bad` | `#a9ae6e` / `#e0a08a` | Status |
| `--radius` / `--radius-card` | `6px` / `10px` | Controls / cards |
| `--bar` | `3.75rem` | Height of the navigation bar |
| `--ease-out` | `cubic-bezier(.16,1,.3,1)` | All motion |

## Type

- **Display:** Libre Caslon Text, at 400, 400 italic and 700. Used for headings, the greeting, the italic sub-line, recent-session terms and the Spanish sentences in the Notebook.
- **UI:** Albert Sans, at 400, 500 and 600. Used for everything else.
- Both fonts are self-hosted through `@fontsource` and imported in `main.tsx`. The app makes no requests to Google Fonts or any other third party, which PRODUCT.md requires.
- Section headings are sentence case in the display font. Never add tracked uppercase labels.

## Layout

- **The bar** (`Bar.tsx`, `Bar.css`) is the only frame around a page. Three places (Today, Quiz, Notebook), then **+ Log**, then Settings. Logging is something you do, not somewhere you go, so it is a button and can be reached from every screen except an open question.
  - **On a computer** it runs along the top, with the brand first: the mark, then the name in the display font. The current place has an olive line under it.
  - **At 760px and below** it moves to the bottom, within reach of a thumb, with an icon over each name. It is sticky, not fixed, so the end of a page never hides behind it. Notices sit above it.
  - A quiz being graded shows beside Quiz: a pulsing dot, with the word "Grading" where there is room.
  - Choosing the place that is already open starts it afresh, so Notebook leads from a word back to the list.
  - Progress, warm-ups and boss battles belong to Today. Sign out is in Settings.
- **Content:** `.view` is centred, 60rem wide with a fluid side gutter. Pages are divided by hairlines and space, not cards.
- **Today** fills the window with the day's scene: words on the left, the place on the right. Below 960px the place sits above the words. See Components.

## The scene

- `Scene.tsx` shows one of five scenes per calendar day: Granada, Toñanes, Salamanca, Cantabria and Sevilla.
- It fills the window on Today, while logging, during a quiz and before a boss battle, and is 26rem tall on sign-in. Pages to read or set up (Quiz, Notebook, Progress, Settings) have no photo at all, never a strip of one. Over the scene sit a warm radial highlight, a left fade and a bottom fade to `--bg`, plus SVG grain.
- **Photos:** each scene loads `public/scenes/<id>.webp` if the file exists. Without it, the scene's three-colour tint gradient shows instead.
- **The hour** (`sky.ts`): the theme decides where, the learner's own clock decides what time it is there. Two gradients are blended into the photo (`--tone` multiplies, `--glow` screens): rose at sunrise, cool in the morning, clear at midday, gold in the evening, violet at dusk, blue at night. They drift between those rather than switch, and follow fixed hours, not the real sunset, which would need the learner's location.
  - Medianoche is always night, as its name says.
  - It sits under the scrims, so `--lit` still brightens whatever hour it is.
  - Every new photo gets it for free. A wash can't change what is in the picture: a photo with street lamps on still reads as evening at noon, so prefer soft daylight without lit lamps.
  - After changing a light or a scrim, measure text contrast at noon with everything lit. Toñanes is the worst case.
- **Caption:** the top-right caption and the `role="img"` label appear only once a real photo has loaded, so the UI never describes an image that isn't there.
- **Photo spec:**
  - 2560×1100 px WebP at quality ~80, under ~300 KB
  - soft, even light with muted greens and ochres; the hour's light is added on top
  - keep the left third calm, because the headline sits over it; put the subject right of centre
  - no people, text or watermarks
- **Credit:** add a `credit` string to the scene's entry in `SCENES` in `Scene.tsx` once a photo exists. Every shipped photo must be the owner's own or properly licensed.
- **Photo sources** (cropped and resized from the originals):
  - Granada: [GrandCelinien](https://commons.wikimedia.org/wiki/File:Granada_-_Alhambra_depuis_Mirador_San_Nicolas_(03).jpg), [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)
  - Salamanca: [liakada-web](https://commons.wikimedia.org/wiki/File:Salamanca,_Puente_Romano_-_54011430016.jpg), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)
  - Sevilla: [Benjamin Smith](https://commons.wikimedia.org/wiki/File:Sevilla_-_Torre_del_Oro_and_river_Guadalquivir_-_2.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

## Components

- `.btn`: the default style is an outline. `.btn.primary` is the solid olive button, with only one per view. `.btn.ghost` is for the quietest actions, such as going back.
- All controls are at least 44px tall.
- `.field` wraps a label `<span>` and its control. Other form building blocks:
  - `fieldset.group` for repeated inputs
  - `.row2` for side-by-side fields, which stack below 760px
  - `.seg` for a two-way choice, using `aria-pressed`
- `.bar > .fill` is driven by `--w` (0–1) and animates with scaleX only. `.empty-track` is a dashed line for a skill that hasn't been measured.
- Quiz (`Assessment.tsx` → `QuizRunner`; also used by the warm-up and boss battles):
  - **The start screen** has a "Practise" select (Mixed, Vocabulary, Grammar, Reading, Listening, Writing, Sentence practice), a study period, Start quiz, and the recent quizzes as plain rows.
  - **Waiting for grading** uses Today's stage, and says the learner can leave.
  - **The question screen** (`.q-stage`, `Question.tsx`, `Question.css`) takes over the window: the bar is hidden and the day's scene fills the background.
    - **One layout before and after the answer.** The sentence, the options and the action button never move. The verdict and explanation appear in `.q-foot`, beside the button.
    - **The Spanish leads.** `.q-sentence` is sized by length (`size-lg`, `size-md`, `size-sm`). Without a Spanish line, the prompt leads instead (`.q-ask.lead`).
    - **The answer lands in the sentence** (`.q-landed`): in `--lamp` when recalled, in ink with a dashed `--lamp` underline when missed. The learner's mistake is small and struck through.
    - **A right answer is the reward.** Light sweeps through the Spanish, a glow swells behind it and embers rise off it (`Embers.tsx`), more of them for each right answer in a row. It never delays Next. Misses stay still, and reduced motion keeps only the colour.
    - **The scene lights up** a step with every answer, right or wrong, through `--lit` (0–1) on `<html>`. A fixed scrim keeps text readable at full light.
    - **Inputs:** `.q-option` buttons (also keys 1–4), a `.q-gap` inside the sentence, a `.q-write` line, `.tile` buttons for word order, and Play and Slowly for listening. The `.accent-bar` and the key numbers are hidden on touch screens.
    - **Leaving** part-way asks first, because a quiz can't be resumed. Warm-ups (the same day) and boss battles can, so they close at once.
  - **Results** (`Results.tsx`, `Results.css`) stay on the same stage. One thing per screen:
    - **The overview** is one panel, laid out so a laptop shows all of it without scrolling. In order of weight: the score, one sentence on what improved, a mark per question, a small XP box, then skills and topics side by side. Graphs and per-question points stay behind "View detailed performance" (`SkillChart.tsx`); clicking a skill opens its own. Every mark, dot and question opens that answer.
    - **The scene steps back.** Results tint and dim the photo with `--accent` mixed into `--bg`, so the tint follows the theme.
    - **Up is `--lamp`, down is `--bad`.** The one use of the lamp colour that isn't a Spanish word: it still means "you got better at this".
    - **Arriving** cross-fades from the last question (`motion.ts`, View Transitions), the panel rises, marks appear in turn and bars move from the old score to the new one. It plays once, never when coming back from an answer or with reduced motion.
    - **Buttons sit at the same height** on every answer page, with "Back to results" always among them. The top left says "← Results"; an X is only for leaving.
    - **One answer per page** (`AnswerReview.tsx`): the question, what the learner answered, the correct answer under it, what went wrong and how to remember it. Tips come from the server (`practice/tips.py`), built from the verb tables and the word bank, never from the model. Where nothing certain can be said, that part is left out.
    - **A second try** ends the review. It reuses the question screen, is judged in the browser (`answers.ts`) and is never saved, so it earns no XP and leaves the score alone. Free sentences and readings can't be retried this way.
    - Embers rise off the score only when everything is right.
    - Text and graphs sit on opaque cards. Never set several answers as one run of text: they read as a single sentence.
- Today (`Today.tsx`, `Today.css`), the home screen. It opens on something to do, never on a report. `POST /api/today` picks one of three layouts, and there are only three:
  - **Question:** the first question of today's warm-up, whenever it can be built a gap in a sentence the learner saved, with when and where it was saved above it (`SavedCue`). The cursor is already in the gap, except on touch screens. It is the same `Question` and `QuizRunner` as a quiz: answering moves nothing, and Next cross-fades into the full-screen warm-up. Listening questions never play by themselves here.
  - **Capture:** when there is nothing to practise yet, one line to type a first word. It carries on into the study form.
  - **Done:** the learner's sentence, complete, then "¡Muy bien! You're done for today." (without the praise when nothing was right), how many words are waiting tomorrow, and the score. Spanish here always says why it is shown ("You saved this", "You remembered this today").
  - **The place lights up for the day.** Dusk until the first answer, a step lighter with each one, fully lit until tomorrow. Going from Today into the warm-up (`.q-stage.day`) must never get darker.
  - **The footer** (`.t-line`) is rank and streak, what comes next, and one thin bar between them. It opens Progress. The boss battle gets a button there only when it can be fought.
  - **An unfinished warm-up is carried on with** the same day. The number of questions shown is always the number built.
- Study (`NewSession.tsx`, `NewSession.css`, `draft.ts`) uses Today's stage. It should feel like jotting something down, not filling in a form.
  - **One line first:** "What did you pick up?" and a large field for the Spanish. Enter opens the rest under it, and that first line never moves.
  - **Then, in order:** what it means, a sentence of the learner's own, where they came across it (optional; the sentence never is, because it is what comes back as a question). Enter walks down the lines and saves on the last. Activity and minutes share one box at the end, already filled in.
  - **Spanish and meaning are separate values**, on screen and in the database. A pasted "pan - bread" is split in the order it was written. If the Spanish line reads as English, the form offers to swap the two; it never swaps by itself.
  - **What is missing is said at the line it is missing from**, one at a time, with the cursor put there.
  - **The draft survives** leaving the page or reloading. Saving, discarding or signing out clears it.
- Progress (`Progress.tsx`, `Progress.css`) opens with the rank as its headline, since that is the line the learner followed here. Then Activity, with the period control beside the only figures it changes, then Skills (`SkillProfile.tsx`): real bars once a skill has 8 answers. While another period loads the old figures stay up, so nothing jumps.
- Settings (`Settings.tsx`, `Settings.css`): what a section is about on the left, its settings on the right, a hairline between sections. They stack on a phone.
  - **Practice:** quiz and warm-up length, listening and speaking on or off, and the Spanish voice and speed. Voice and speed are saved on the device, the rest on the server.
  - **Appearance:** the themes, unlocked by rank.
  - **Motion:** a `.seg` with "Follow my device" and "Always reduce". "Always reduce" sets `data-motion="reduce"` on `<html>`, which index.css treats like `prefers-reduced-motion`.
  - **Account:** who is signed in and Sign out, signing out other devices, and changing the password.
  - **Reset all data:** its `.btn.danger-btn` stays disabled until the password is entered and RESET is typed.
- Boss (`Boss.tsx`): the stages and the pass rules on Today's stage, then the runner. The result card is `.boss-result.won` / `.lost`, with a `.boss-stages` table. Every stage is labelled "Passed" or "Not yet" in words.
- Notebook (`Notebook.tsx`, `Notebook.css`, with the word list in `WordBank.tsx`) holds everything the learner kept. It is a page to read: no photo, no cards in the lists, 60rem wide throughout.
  - **By day** (the default): their sentences lead, in the display font, under Today, Yesterday, a weekday or a date. Under them the words with their meanings, then one small line for where, what and how long. Edit and Delete appear at the end of that line when the entry is pointed at or focused. Touch screens show only Edit, with Delete inside it.
  - **Editing** happens in place and covers the sentences, the meanings and where it was met, not the words themselves. A corrected meaning changes on the word's page too, and the other way round.
  - **Hide translations** covers every meaning until it is tapped, for a casual look back. Nothing is scored and it never counts as a review.
  - **By word:** the word, its meaning and their newest sentence with it. Everything from the dictionary waits on the word's own page.
  - **Golden words** (`.lit`, `--lamp`) are ones they got right the last time they were asked. The notebook fills with light as they learn. It marks the word, not the link: links are shown by the underline. A line at the top says what it means, and only once something is lit.
  - **The server cuts the sentences up** (`lexicon/notebook.py`). A kept phrase wins over the words in it, and a form never logged is only matched by how it reads there, so "mi casa" isn't a form of *casar*.
  - **Going back** from a word returns to the same search, order, scroll position and focus.
  - **A word's page** (`Word.tsx`, `Word.css`) is one continuous page, 46rem wide, divided by hairlines and never by cards. In order:
    - the word, then its meaning, edited in place with the pencil. With no meaning yet, the question "What does it mean?" stands there instead
    - "From your life": their sentences, with the word marked in them. This is the only place on the page they appear
    - the forms they met, one line of grammar each ("Imperfect subjunctive · yo"), or a phrase word by word, then linked phrases
    - reference, folded to a line each (`.w-fold`): all meanings, other examples, conjugation, history. A search for a form they haven't met opens the conjugation at that form
  - **The conjugation table** (`.conj`) sits in a horizontally scrollable `.conj-scroll` so the page itself never scrolls sideways. Forms the learner has logged are `<mark>`ed with an olive outline. The table shows the main tenses and persons by default, with a toggle for all of them.
  - Source attribution sits in `.foot` under the page.
- A model or grammar checker outage is a `.hint` on the quiz start screen, the only place it changes anything.
- `.card` and `.panel` are translucent surfaces. `.notice` is the save confirmation and `.error` the error box.

## Rules

- No kicker or eyebrow above headings. No progress rings or sparklines. No rows of icon cards.
- Ship no placeholders. Features that aren't built (such as challenges) get no nav item or button.
- Skills read "Not yet assessed" until there is real assessment data. Never show an invented CEFR level.
- Rank is an activity rank, not a proficiency claim.
- Keep the focus ring visible (2px accent). The question screen's text fields show focus with a `--lamp` underline and caret instead. `prefers-reduced-motion` turns off all transitions and animations.

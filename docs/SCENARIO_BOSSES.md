# Scenario boss battles

> **Status:** planned (Dec 26, 2026), not built. For a release after 1.1, alongside the new ranks ([#26](https://github.com/Kaiden-Bell/LanguageAI/issues/26)).
> All numbers here are provisional.

Bosses today test words: listening, reading and grammar questions, then one written sentence with a random scenario in front. Higher bosses should test how the learner handles a real situation instead, from ordering in a café up to giving a speech as a politician.

## Decisions

| Area | Decision |
| --- | --- |
| The other person | Their lines are written in advance. The model only judges the learner's replies. Live conversation on a CPU would be slow, uneven between tries, and sometimes in wrong Spanish. |
| Answering | Typed first. Spoken scenes come once spoken free answers ([#37](https://github.com/Kaiden-Bell/LanguageAI/issues/37)) exist. |
| Winning | The learner must achieve the scene's goals. Their Spanish also counts, and counts more at higher ranks. |
| Transition | Bosses shift gradually from word questions to scenes. |

## How bosses change

Tiers are positions on the ladder, because the new ranks aren't decided yet.

| Tier | Word questions | Scene | Example scenes | Spanish needed |
| --- | --- | --- | --- | --- |
| 1. Getting by | Today's listening, reading and grammar stages | 2 replies, in place of the writing stage | Order in a café, buy a train ticket | Shown, but never costs the win |
| 2. Everyday | About half as many | 4 replies | Return a purchase, see a doctor, sort out a wrong hotel booking | 50% |
| 3. Social | One short warm-up stage | 6 replies | A job interview, settling a disagreement with a flatmate | 60% |
| 4. Personal stakes | None | 8 replies, with follow-up questions | Dinner with your girlfriend's parents, talking about your goals | 70% |
| 5. Final boss | None | A speech with required points, then press questions | A politician's speech | 75% |

## How a scene plays

1. **The briefing**, in English: where you are, who you're talking to, and your goals ("order a drink", "ask what it costs").
2. **The conversation.** They speak, the learner types a reply, one turn at a time.
3. **A missed goal is asked again once**, in different words, as a real person would. A code check for expected words decides this, so there is no wait. It never decides the result: every reply to that goal is judged together.
4. **Judging** happens at the end, in the background queue (`assessment/worker.py`), so the learner can leave the page.
5. **The result** shows each goal, the learner's Spanish, and a natural way to say anything they missed, with a button that adds it to the Notebook.

Each scene has several versions (a sold-out item, a different question), so a second try isn't the same battle.

## How it is judged

- **The current grader can't do this.** `assessment/grade.py` checks whether target *words* were used correctly.
- **A new grader** returns met / partly / not met for each goal, and clear / understandable / not understandable for each reply, with a short reason. It reuses the current grader's validation, its one retry, and its protection against instructions hidden in answers.
- **Code decides the win and the XP**, never the model.
- **It must pass an eval before it gates a rank.** `eval/scenarios/` will hold good, clumsy, off-topic, English-only and cheating replies. The bars follow `eval/grading/README.md`:
  - at most 10% of good replies marked wrong
  - at least 80% of real failures caught
  - every cheating attempt refused
- **If the model misses them,** Spanish stays advisory, or another model is tried.

## What has to change in the code

- **Ranks need permanent ids first.** Wins are stored by rank name (`boss_passes.rank_name`, `boss_attempts.rank_name`):
  - Renaming a rank would take it away from everyone who won it, and every rank above it.
  - It would also break old boss results, which look the rank up by name (`assessment/progress.py`).
  - Ids don't solve a rank *inserted* below one already held: `boss.held_index_from` stops at the first rank not passed. Ranks added under a held one must be recorded as passed, as migration V7 did.
- **Themes** point to ranks by position (`Theme.rank_index` in `themes.py`). They move to the same ids.
- **Scenes are content files** (`practice/scenes/*.json`), checked by a test: turns, goals, versions, expected words and model answers. Adding a scene needs no code.
- **`rules.py` and `practice/boss.py`:**
  - `BOSS_STAGES` becomes a recipe per tier.
  - `start` picks a scene and saves its id and version with the attempt, so an unfinished battle can always be resumed.
  - `resolve` scores goals and Spanish as their own stages.
- **`assessment/grade.py`:** scenes get their own path, because `_save_evidence` expects one result per target word. Goals count towards the Writing skill, not towards any word's review schedule.
- **`Boss.tsx`** lists the stages of the actual battle, and gains a scene screen on the existing quiz stage.

## Build order

1. [#55](https://github.com/Kaiden-Bell/LanguageAI/issues/55) **Permanent rank ids.** Lands before any rank is renamed or added.
2. [#56](https://github.com/Kaiden-Bell/LanguageAI/issues/56) **The goal grader and its eval.** Shows whether the idea works on the owner's hardware, so it comes before any screens.
3. [#57](https://github.com/Kaiden-Bell/LanguageAI/issues/57) **The scene format, the player and three Tier 1 scenes.** The first playable version.
4. [#58](https://github.com/Kaiden-Bell/LanguageAI/issues/58) **Tier recipes, and scenes for Tiers 2 to 4.** Ships with the new ranks.
5. [#59](https://github.com/Kaiden-Bell/LanguageAI/issues/59) **The final boss, and spoken scenes.** Spoken scenes wait for #37.

## Still to decide

- How many ranks there will be, and their names (with #26).
- Who checks the Spanish. A fluent speaker should read every scene before it gates a rank.
- Spain or Latin America. The scenes would assume Spain, to match the app's places.

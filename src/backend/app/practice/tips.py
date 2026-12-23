"""Why an answer was wrong, and one way to remember the right one.

Built from the verb tables, the word bank and the learner's own sentences, never from the model, so a
tip can't teach something false. Where there is nothing certain to say, a part is left out.
"""

import json
import sqlite3

from ..lexicon.analyze import tokens
from ..lexicon.grammar_terms import PERSONS, TENSES
from ..lexicon.verbs import FormMatch, VerbData, cells_for
from .check import missing_words, normalize, plain
from .context import EntryCtx, short_gloss
from .templates import FALLBACK, same_meaning

PREPOSITIONS = {"a", "al", "de", "en", "hasta", "para", "por", "sin"}
PRONOUNS = {"me", "te", "se", "nos", "le", "les"}


def _finite(table: dict | None, infinitive: str, form: str) -> list[FormMatch]:
    return [c for c in cells_for(table, infinitive, normalize(form)) if c.tense in TENSES and c.person in PERSONS]


def _who(person: str) -> str:
    who = PERSONS[person]["who"].replace("you (formal)", "formal you")
    return f"“{PERSONS[person]['label']}” ({who})"


def _reading(cell: FormMatch) -> str:
    return f"{PERSONS[cell.person]['label']}, {TENSES[cell.tense]['label']}"


def _tense_rule(tense: str) -> str:
    return f"The {TENSES[tense]['label']} is for {TENSES[tense]['when']}."


def _person_rule(table: dict, target: FormMatch, form: str) -> str:
    """An ending that holds for every verb, or else the pair this verb is easiest to mix up in."""
    label, tense = TENSES[target.tense]["label"], target.tense
    if target.person == "nos" and form.endswith("mos"):
        return "“Nosotros” forms end in “mos” in every tense."
    if target.person == "3p" and form.endswith("n"):
        return "“Ellos / ellas / ustedes” forms end in “n” in every tense."
    if target.person == "tu" and tense == "pret" and form.endswith("ste"):
        return "In the preterite, “tú” forms end in “ste”."
    if target.person == "tu" and form.endswith("s"):
        return "“Tú” forms end in “s” in almost every tense."
    cells = table["tenses"].get(tense, {})
    yo, el = (cells.get(p, [None])[0] for p in ("yo", "3s"))
    if yo and el and target.person in ("yo", "3s"):
        if yo == el:
            return f"In the {label}, “yo” and “él / ella” share one form: {yo}."
        return f"Learn the {label} as a pair: yo {yo}, él / ella {el}."
    return _tense_rule(tense)


def _verb(table: dict, infinitive: str, form: str, given: str, target: FormMatch) -> dict:
    form = normalize(form)
    # A form can be several cells at once: read it as the one closest to what was asked.
    cells = sorted(_finite(table, infinitive, given), key=lambda c: (c.tense != target.tense) + (c.person != target.person))
    got = cells[0] if cells else None
    if plain(given) == plain(form):
        missed = (f"The accent changes the meaning: “{normalize(given)}” is {_reading(got)}, and “{form}” is {_reading(target)}."
                  if got else f"Right word, but the accents are off: it’s “{form}”.")
    elif normalize(given) == infinitive:
        missed = f"“{infinitive}” is the infinitive. Here it has to change to match {_who(target.person)}."
    elif got is None:
        missed = f"“{given.strip()}” isn’t a form of “{infinitive}”. This needed {_reading(target)}."
    elif got.tense == target.tense:
        missed = f"Right verb and tense, wrong person: “{normalize(given)}” goes with {_who(got.person)}, and this needed {_who(target.person)}."
    elif got.person == target.person:
        return {"missed": f"Right verb and person, wrong tense: “{normalize(given)}” is {TENSES[got.tense]['label']}, "
                          f"and this needed the {TENSES[target.tense]['label']}.",
                "remember": _tense_rule(target.tense)}
    else:
        missed = f"“{normalize(given)}” is {_reading(got)}. This needed {_reading(target)}."
    return {"missed": missed, "remember": _person_rule(table, target, form)}


def _seen_in(e: EntryCtx, asked: str) -> str | None:
    """A sentence to hang the word on: the learner's own first."""
    others = [x for x in e.examples if normalize(x.es) != normalize(asked)]
    own = next((x for x in others if x.source == "LEARNER"), None)
    if own:
        return f"Tie it to your own sentence: “{own.es}”"
    x = next((x for x in others if x.en), None)
    return f"Picture it in a sentence: “{x.es}” ({x.en})" if x else None


def _gloss_of(word: str, entries: list[EntryCtx]) -> str | None:
    key = normalize(word)
    own = next((short_gloss(e.translation) for e in entries if e.translation and normalize(e.headword) == key), None)
    return own or next((g for w, g, _ in FALLBACK if w == key), None)


def _word_for(gloss: str, entries: list[EntryCtx]) -> str | None:
    key = normalize(gloss)
    for e in entries:
        if key in {normalize(short_gloss(e.translation, n) or "") for n in (60, 80)}:
            return e.headword
    return next((w for w, g, _ in FALLBACK if normalize(g) == key), None)


def _order(given: str, answer: str, verbs: VerbData) -> dict:
    want, got = tokens(answer), tokens(given)
    right = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
    missed = (f"You had “{' '.join(want[:right])}” right. “{want[right]}” comes next." if 0 < right < len(want)
              else f"It starts with “{want[0]}”.")
    for a, b in zip(want, want[1:]):
        if a in PRONOUNS and any(m.person in PERSONS for m in verbs.matches(b)):
            return {"missed": missed, "remember": f"Short pronouns like “{a}” go right before the verb: “{a} {b}”."}
    return {"missed": missed, "remember": "Learn it as one chunk: say the whole line aloud a few times."}


def tip(item: sqlite3.Row, answer: str, outcome: str, e: EntryCtx, entries: list[EntryCtx], verbs: VerbData) -> dict | None:
    """{"missed", "remember"}, either of them None, for one answer that wasn't a HIT."""
    kind, given = item["item_type"], item["response_text"] or ""
    payload, key = json.loads(item["payload_json"] or "{}"), json.loads(item["answer_json"] or "{}")
    if outcome == "HIT" or kind == "READ_ALOUD":  # a reading has its own word-by-word result
        return None
    asked = payload.get("spanish") or payload.get("tts") or ""
    if payload.get("cloze"):
        asked = f"{payload['cloze']['before']}{answer}{payload['cloze']['after']}"

    if kind == "WRITE":
        return {"missed": None, "remember": _seen_in(e, given)}
    if kind == "SCRAMBLE":
        return _order(given, answer, verbs)
    if kind == "DICTATION":
        lost = missing_words(given, answer)
        if len(lost) > 3:
            return {"missed": "Most of the sentence got away this time.",
                    "remember": "Play it slowly, one or two words at a time, and write each piece before the next."}
        words = ", ".join(f"“{w}”" for w in lost)
        return {"missed": f"You didn’t catch {words}." if lost else "You had the words, but not in this order, or with extra ones.",
                "remember": f"Play it slowly and listen for {'it' if len(lost) == 1 else 'them'}." if lost else "Play it slowly and follow along."}

    if kind == "FORM_ID":
        cells = _finite(e.table, e.headword, asked)
        target = next((c for c in cells if f"{PERSONS[c.person]['who']} · {TENSES[c.tense]['label']}" == answer), None)
        if not target:
            return None
        who, _, tense = given.partition(" · ")
        same_person, same_tense = who == PERSONS[target.person]["who"], tense == TENSES[target.tense]["label"]
        if same_person:
            return {"missed": f"You had the person right. The tense is {TENSES[target.tense]['label']}, not {tense}.",
                    "remember": _tense_rule(target.tense)}
        lead = "You had the tense right, but" if same_tense else "Look at the ending:"
        return {"missed": f"{lead} “{asked}” goes with {_who(target.person)}.",
                "remember": _person_rule(e.table, target, normalize(asked))}

    # A verb form was asked for: typed, heard, or blanked out of a sentence or phrase.
    infinitive, table = e.headword, e.table
    if kind == "CLOZE" and e.kind == "PHRASE":
        word = next((w for w in e.phrase_words if normalize(w["surface"]) == normalize(answer)), {})
        infinitive = word.get("lemma") or ""
        table = verbs.table(infinitive) if word.get("pos") == "VERB" else None
    if kind in ("CONJUGATE", "CLOZE", "LISTEN_PICK") and table:
        cells = [c for c in _finite(table, infinitive, answer) if key.get("tense") in (None, c.tense)]
        named = [c for c in cells if f" for {PERSONS[c.person]['label']} (" in item["prompt"]]
        if cells:
            return _verb(table, infinitive, answer, given, (named or cells)[0])
        before = tokens(payload.get("cloze", {}).get("before", ""))
        if normalize(answer) == infinitive and before and before[-1] in PREPOSITIONS:
            return {"missed": f"This needed the infinitive, “{infinitive}”.",
                    "remember": f"After a preposition like “{before[-1]}”, a verb stays in the infinitive."}

    meaning = short_gloss(e.translation)
    if kind in ("SENTENCE_MEANING", "TRANSLATION_TF"):
        clue = f"The word to spot is “{e.headword}”: {meaning}." if meaning else None
        if kind == "TRANSLATION_TF":
            really = (key.get("explain") or "").removeprefix(f"{asked} = ")
            missed = f"It really means “{really}”" if answer == "False" else "That translation was right."
            return {"missed": missed, "remember": clue}
        return {"missed": clue, "remember": _seen_in(e, asked)
                or f"Find “{e.headword}” first, then drop every translation that leaves it out."}
    if kind == "MEANING_MC":
        other = _word_for(given, entries)
        # Quizzes made before the options were checked for this could offer two right answers.
        if other == e.headword or same_meaning(given, e.translation):
            return {"missed": f"“{given}” fits “{e.headword}” too. The question was unfair, not your answer.",
                    "remember": _seen_in(e, asked)}
        missed = f"“{given}” is “{other}”, a different word." if other else None
    elif plain(given) == plain(answer):
        missed = f"Right word, but the accents are off: it’s “{answer}”."
    elif kind == "CLOZE" and normalize(given) in {normalize(e.headword), *(normalize(f) for f, _ in e.forms)}:
        missed = f"Right word, wrong form: this sentence needs “{answer}”."
    else:
        other = _gloss_of(given, entries)
        missed = f"“{normalize(given)}” means “{other}”." if other else None
        if not missed and meaning:
            missed = f"The clue was “{meaning}”, and that is “{answer}”."
    remember = _seen_in(e, asked) or (
        f"Learn it inside the line, not alone: “{asked.strip()}”" if kind == "CLOZE"
        else f"Log one sentence of your own with “{e.headword}”. A word you have used is easier to recall.")
    return {"missed": missed, "remember": remember}

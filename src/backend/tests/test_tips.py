"""What a missed answer is told: why it was wrong, and how to remember the right one."""

import json

import pytest
from test_assessments import api, app_factory, grammar, log_study, model  # noqa: F401  (fixtures)
from test_practice import bank, entry, verbs  # noqa: F401  (fixtures)

from app.practice.context import Example
from app.practice.tips import tip


def _tip(verbs, e, kind, given, answer, *, prompt="", payload=None, tense=None, outcome="MISS", entries=None):  # noqa: F811
    item = {"item_type": kind, "response_text": given, "prompt": prompt,
            "payload_json": json.dumps(payload or {}), "answer_json": json.dumps({"tense": tense})}
    return tip(item, answer, outcome, e, entries or [e], verbs)


def _conjugate(verbs, given, answer, person, tense="pret", infinitive="querer"):  # noqa: F811
    e = entry(1, infinitive, pos="VERB", verbs=verbs)
    return _tip(verbs, e, "CONJUGATE", given, answer, prompt=f"Write “{infinitive}” for {person} (x), preterite.", tense=tense)


@pytest.mark.parametrize("given, missed, remember", [
    ("quise", "wrong person", "yo quise, él / ella quiso"),
    ("quiere", "wrong tense", "a completed action in the past"),
    ("querer", "is the infinitive", "yo quise, él / ella quiso"),
    ("casa", "isn’t a form of “querer”", "yo quise, él / ella quiso"),
])
def test_a_wrong_verb_form_says_what_was_off(verbs, given, missed, remember):  # noqa: F811
    t = _conjugate(verbs, given, "quiso", "él / ella / usted")
    assert missed in t["missed"] and remember in t["remember"]


def test_an_accent_that_changes_the_person_is_explained(verbs):  # noqa: F811
    e = entry(1, "extrañar", pos="VERB", verbs=verbs)
    t = _tip(verbs, e, "CONJUGATE", "extraño", "extrañó", prompt="for él / ella / usted (", tense="pret", outcome="PARTIAL")
    assert t["missed"] == ("The accent changes the meaning: “extraño” is yo, present, and “extrañó” is"
                           " él / ella / usted, preterite.")


def test_ending_rules_are_only_given_where_the_form_follows_them(verbs):  # noqa: F811
    e = entry(1, "hablar", pos="VERB", verbs=verbs)
    for tense, people in e.table["tenses"].items():
        for person, label, ending in (("nos", "nosotros", "mos"), ("3p", "ellos / ellas / ustedes", "n")):
            if tense.startswith("imp_") or person not in people:
                continue
            t = _tip(verbs, e, "CONJUGATE", "casa", people[person][0], prompt=f"for {label} (", tense=tense)
            assert people[person][0].endswith(ending) and f"“{ending}” in every tense" in t["remember"]


def test_who_and_when_separates_the_person_from_the_tense(verbs):  # noqa: F811
    e = entry(1, "hablar", pos="VERB", verbs=verbs)
    ask = {"payload": {"spanish": "hablamos"}, "tense": "pres"}
    assert "tense is present" in _tip(verbs, e, "FORM_ID", "we · future", "we · present", **ask)["missed"]
    assert "tense right" in _tip(verbs, e, "FORM_ID", "I · present", "we · present", **ask)["missed"]


def test_a_vocabulary_miss_names_the_word_that_was_picked_and_uses_the_learners_sentence(verbs):  # noqa: F811
    entries = bank(verbs)
    maleta = entry(9, "atraco", translation="robbery", examples=[Example("Vi el atraco.", None, "LEARNER")])
    entries.append(maleta)
    t = _tip(verbs, maleta, "MEANING_MC", "suitcase", "robbery", payload={"spanish": "atraco"}, entries=entries)
    assert t == {"missed": "“suitcase” is “maleta”, a different word.", "remember": "Tie it to your own sentence: “Vi el atraco.”"}
    t = _tip(verbs, maleta, "REVERSE_MC", "maleta", "atraco", entries=entries)
    assert t["missed"] == "“maleta” means “suitcase”."


def test_an_answer_that_was_also_right_is_not_called_wrong(verbs):  # noqa: F811
    e = entry(1, "lejos", translation="far")
    assert "unfair" in _tip(verbs, e, "MEANING_MC", "far away", "far", payload={"spanish": "lejos"})["missed"]


def test_word_order_dictation_and_an_infinitive_after_a_preposition(verbs):  # noqa: F811
    phrase = bank(verbs)[3]
    t = _tip(verbs, phrase, "SCRAMBLE", "extrañan te mucho", "te extrañan mucho")
    assert t == {"missed": "It starts with “te”.", "remember": "Short pronouns like “te” go right before the verb: “te extrañan”."}
    assert "“mucho”" in _tip(verbs, phrase, "DICTATION", "te extrañan", "te extrañan mucho")["missed"]
    para = entry(7, "para hablar", kind="PHRASE", phrase_words=[{"surface": "hablar", "lemma": "hablar", "pos": "VERB"}])
    t = _tip(verbs, para, "CLOZE", "hablo", "hablar", payload={"cloze": {"before": "para ", "after": ""}})
    assert "After a preposition like “para”" in t["remember"]


def test_true_or_false_gives_the_real_meaning_and_a_lone_word_still_gets_a_tip(verbs):  # noqa: F811
    e = entry(1, "lejos", translation="far", examples=[Example("Estoy lejos.", "I am far away.", "TATOEBA")])
    item = {"item_type": "TRANSLATION_TF", "response_text": "True", "prompt": "", "payload_json": json.dumps({"spanish": "Estoy lejos."}),
            "answer_json": json.dumps({"explain": "Estoy lejos. = I am far away."})}
    assert tip(item, "False", "MISS", e, [e], verbs) == {
        "missed": "It really means “I am far away.”", "remember": "The word to spot is “lejos”: far."}
    t = _tip(verbs, e, "CLOZE", "perra", "lejos", payload={"cloze": {"before": "Estoy ", "after": "."}})
    assert t == {"missed": "The clue was “far”, and that is “lejos”.",
                 "remember": "Learn it inside the line, not alone: “Estoy lejos.”"}


def _take(api, focus):  # noqa: F811
    quiz = api.post("/api/assessments", json={"focus": focus, "listening": False}).json()
    for item in quiz["items"]:
        body = {"item_id": item["id"], "text": "xyz"}
        quiz = api.post(f"/api/assessments/{quiz['id']}/answers", json=body).json()
        if quiz["status"] != "GRADED":
            assert all(i["tip"] is None for i in quiz["items"])
    return quiz


def test_a_finished_quiz_carries_tips_and_the_score_after_each_answer(api):  # noqa: F811
    log_study(api, terms=["hablar", "comer", "vivir", "llegar", "salir"])
    quiz = [_take(api, "GRAMMAR") for _ in range(3)][-1]
    assert quiz["status"] == "GRADED"
    assert any(i["tip"] and i["tip"]["missed"] for i in quiz["items"])
    grammar = next(s for s in quiz["progress"]["skills"] if s["key"] == "GRAMMAR")
    assert [s["item_id"] for s in grammar["steps"]] == [i["id"] for i in quiz["items"] if i["skill"] == "GRAMMAR"]
    assert grammar["steps"][-1]["score"] == grammar["after"]["score"]
    if grammar["before"]["score"] is not None:
        assert grammar["trail"][-1] == grammar["before"]["score"]
    assert api.get(f"/api/assessments/{quiz['id']}").json()["items"] == quiz["items"]

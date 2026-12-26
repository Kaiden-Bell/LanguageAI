"""Which forms get the "irregular" label."""

import pytest

from app.lexicon.regular import is_irregular
from app.lexicon.verbs import VerbData
from tests.test_word_bank import add, make_client, sources


@pytest.fixture(scope="module")
def verbs(verb_data_path):
    return VerbData(verb_data_path)


def irregular(verbs, infinitive):
    table = verbs.table(infinitive)
    odd = {f for key in ("ger", "part") for f in table[key] if is_irregular(infinitive, key, None, f)}
    return odd | {f for tense, cells in table["tenses"].items() for person, forms in cells.items() for f in forms
                  if is_irregular(infinitive, tense, person, f)}


@pytest.mark.parametrize("infinitive", ["hablar", "comer", "vivir", "buscar", "llegar", "leer", "extrañar"])
def test_regular_verbs_and_spelling_changes_have_no_irregular_forms(verbs, infinitive):
    assert irregular(verbs, infinitive) == set()


@pytest.mark.parametrize("infinitive,odd,plain", [
    ("querer", {"quiero", "quise", "querré", "quiera"}, {"queremos", "quería", "queriendo", "querido"}),
    ("tener", {"tengo", "tiene", "tuve", "tendré"}, {"tenemos", "tenía", "tenido"}),
    ("ir", {"voy", "fui", "iba", "yendo"}, {"iré", "ido"}),
    ("dormir", {"duermo", "durmió", "durmiendo"}, {"dormimos", "dormí", "dormiré"}),
    ("escribir", {"escrito"}, {"escribo", "escribiendo"}),
    ("jugar", {"juego", "juegue"}, {"jugamos", "jugué"}),
])
def test_irregular_forms_are_told_from_the_regular_ones_of_the_same_verb(verbs, infinitive, odd, plain):
    found = irregular(verbs, infinitive)
    assert odd <= found and not plain & found


@pytest.mark.parametrize("tense,person,form,odd", [
    ("part", None, "argüido", False), ("impf", "yo", "argüía", False), ("pret", "3s", "arguyó", False),
    ("pres", "yo", "arguyo", True),
])
def test_a_verb_spelled_with_a_diaeresis_keeps_its_sound(tense, person, form, odd):
    assert is_irregular("argüir", tense, person, form) is odd


def test_the_word_page_marks_met_forms_and_the_table(settings):
    client = make_client(settings, sources(enabled=False))
    try:
        add(client, "quiero", "queremos", "dímelo", "busqué")
        met = {}
        for item in client.get("/api/bank").json()["items"]:
            detail = client.get(f"/api/bank/{item['id']}").json()
            met |= {f["form"]: f["irregular"] for f in detail["forms"]}
            if item["headword"] == "querer":
                present = next(r for r in detail["conjugation"]["rows"] if r["tense"] == "pres")
                assert present["irregular"]["yo"] == ["quiero"] and "nos" not in present["irregular"]
        assert met == {"quiero": True, "queremos": False, "dímelo": True, "busqué": False}
    finally:
        client.__exit__(None, None, None)

"""Word bank: analysis, online sources (faked), enrichment and the /api/bank endpoints."""

import json
from contextlib import closing
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db
from app.lexicon import bank, cache
from app.lexicon.analyze import analyze
from app.lexicon.sources import LexiconSources, SourceUnavailable
from app.lexicon.verbs import VerbData
from app.main import create_app

from conftest import BOOTSTRAP_PASSWORD, NEW_PASSWORD, set_owner_password, sign_in


@pytest.fixture(scope="module")
def verbs(verb_data_path):
    return VerbData(verb_data_path)


# ---------------------------------------------------------------- analysis


def forms(word):
    return [(f.tense, f.person) for f in word.forms]


def test_extranan_is_third_person_plural_present_of_extranar(verbs):
    a = analyze("extrañan", verbs)
    assert a.kind == "WORD"
    assert (a.head.lemma, a.head.pos) == ("extrañar", "VERB")
    assert forms(a.head) == [("pres", "3p")]


def test_phrase_keeps_function_words_as_context(verbs):
    a = analyze("Te extrañan mucho", verbs)
    assert a.kind == "PHRASE"
    assert [(w.surface, w.lemma, w.pos) for w in a.words] == [
        ("te", "te", "FUNCTION"), ("extrañan", "extrañar", "VERB"), ("mucho", "mucho", None),
    ]
    assert [w.lemma for w in a.content_words] == ["extrañar", "mucho"]


@pytest.mark.parametrize("text,lemma,expected", [
    ("fui", "ir", ("pret", "yo")),
    ("hablaríamos", "hablar", ("cond", "nos")),
    ("dijeron", "decir", ("pret", "3p")),
    ("extrañábamos", "extrañar", ("impf", "nos")),
])
def test_irregular_and_compound_endings(verbs, text, lemma, expected):
    head = analyze(text, verbs).head
    assert head.lemma == lemma and expected in forms(head)


def test_ambiguous_forms_list_every_reading(verbs):
    head = analyze("hablamos", verbs).head
    assert {("pres", "nos"), ("pret", "nos")} <= set(forms(head))
    assert analyze("fui", verbs).head.alternatives == ["ser"]


def test_attached_pronouns_are_split_off(verbs):
    head = analyze("extrañarte", verbs).head
    assert (head.lemma, head.clitics, forms(head)) == ("extrañar", ["te"], [("inf", None)])
    head = analyze("dímelo", verbs).head
    assert (head.lemma, head.clitics) == ("decir", ["me", "lo"])


def test_no_verb_reading_after_a_determiner(verbs):
    assert analyze("mi casa", verbs).words[1].pos is None


def test_unknown_word_and_missing_verb_data_degrade_gracefully(tmp_path):
    no_data = VerbData(tmp_path / "missing.db")
    head = analyze("extrañan", no_data).head
    assert (head.lemma, head.pos, head.forms) == ("extrañan", None, [])


# ---------------------------------------------------------------- sources (HTTP faked)

WIKTIONARY = {
    "extrañar": {"es": [{"partOfSpeech": "Verb", "language": "Spanish", "definitions": [
        {"definition": 'to <a href="/wiki/miss">miss</a> <span class="mention-gloss">(someone or something)</span> [with a]',
         "parsedExamples": [{"example": "<b>Te extraño</b> mucho.", "translation": "I miss you a lot."}]},
        {"definition": 'to find <style data-mw-deduplicate="x">.mw-parser-output .x{font-style:italic}</style>odd/strange'},
    ]}]},
    "maletas": {"es": [{"partOfSpeech": "Noun", "definitions": [{"definition":
        '<span class="form-of-definition use-with-mention">plural of <span class="form-of-definition-link">'
        '<i lang="es"><a href="/wiki/maleta#Spanish">maleta</a></i></span></span>'}]}]},
    "maleta": {"es": [{"partOfSpeech": "Noun", "definitions": [{"definition": "suitcase"}]}]},
    "mucho": {"es": [{"partOfSpeech": "Adverb", "definitions": [{"definition": "much, a lot"}]}]},
    "casa": {"es": [{"partOfSpeech": "Noun", "definitions": [{"definition": "house"}]},
                    {"partOfSpeech": "Verb", "definitions": [{"definition":
                        '<span class="form-of-definition">third-person singular present of '
                        '<span class="form-of-definition-link"><a href="/wiki/casar">casar</a></span></span>'}]}]},
}
TATOEBA = {"data": [
    {"id": 1, "text": "Extraño.", "translations": [[{"lang": "eng", "text": "Strange."}]]},
    {"id": 2, "text": "Extrañan Boston.", "translations": [[{"lang": "eng", "text": "They miss Boston."}]]},
    {"id": 3, "text": "Te extrañé.", "translations": [[{"lang": "eng", "text": "I missed you."}]]},
    {"id": 4, "text": "¿Me extrañaste?", "translations": [[], [{"lang": "eng", "text": "Did you miss me?"}]]},
    {"id": 5, "text": "Somos extrañas.", "translations": [[{"lang": "eng", "text": "We're strange."}]]},
    {"id": 6, "text": "No hay traducción.", "translations": [[{"lang": "fra", "text": "Pas d'anglais."}]]},
]}


def fake_web(request: httpx.Request) -> httpx.Response:
    url = request.url
    if url.host == "en.wiktionary.org":
        word = url.path.rsplit("/", 1)[-1]
        from urllib.parse import unquote

        body = WIKTIONARY.get(unquote(word))
        return httpx.Response(200, json=body) if body else httpx.Response(404)
    if url.host == "api.tatoeba.org":
        return httpx.Response(200, json=TATOEBA if url.params["q"] == "extrañar" else {"data": []})
    if url.host == "api.mymemory.translated.net":
        q = url.params["q"]
        return httpx.Response(200, json={"responseStatus": 200, "quotaFinished": False,
                                         "responseData": {"translatedText": f"EN({q})"}})
    return httpx.Response(500)


def sources(handler=fake_web, enabled=True):
    return LexiconSources(enabled, transport=httpx.MockTransport(handler))


def test_wiktionary_glosses_examples_and_form_of_links():
    s = sources()
    entry = s.wiktionary("extrañar")["entries"][0]
    assert entry["pos"] == "Verb" and entry["form_of"] == []
    assert entry["senses"][0]["gloss"] == "to miss (someone or something)"
    assert entry["senses"][0]["examples"] == [{"es": "Te extraño mucho.", "en": "I miss you a lot."}]
    assert entry["senses"][1]["gloss"] == "to find odd/strange"  # inline template CSS dropped
    assert s.wiktionary("maletas")["entries"][0]["form_of"] == ["maleta"]
    assert s.wiktionary("zzzz") is None


def test_tatoeba_keeps_only_sentences_with_an_english_translation():
    got = sources().tatoeba("extrañar")
    assert [g["es"] for g in got][:2] == ["Extraño.", "Extrañan Boston."]
    assert "No hay traducción." not in [g["es"] for g in got]
    assert got[3]["en"] == "Did you miss me?"  # translation in a later group


def test_failing_source_raises_unavailable_and_opens_the_breaker():
    calls = []

    def down(request):
        calls.append(request)
        raise httpx.ConnectError("down")

    s = sources(down)
    for _ in range(5):
        with pytest.raises(SourceUnavailable):
            s.wiktionary("hola")
    assert len(calls) == 3  # the breaker skips the rest


def test_disabled_sources_never_touch_the_network():
    s = sources(lambda r: pytest.fail("network used"), enabled=False)
    with pytest.raises(SourceUnavailable):
        s.translate("hola")


def test_cache_fetches_once_and_keeps_good_data_through_outages(tmp_path):
    conn = db.connect(tmp_path / "c.db")
    db.migrate(conn)
    calls = []

    def fetch():
        calls.append(1)
        return {"x": 1}

    assert cache.cached(conn, "T", "k", fetch) == ("ok", {"x": 1})
    assert cache.cached(conn, "T", "k", fetch) == ("ok", {"x": 1})
    assert len(calls) == 1

    def broken():
        raise SourceUnavailable("down")

    conn.execute("UPDATE lookup_cache SET fetched_at = '2000-01-01T00:00:00Z'")
    conn.commit()
    assert cache.cached(conn, "T", "k", broken) == ("ok", {"x": 1})  # stale but good
    assert cache.cached(conn, "T", "other", broken) == ("error", None)


# ---------------------------------------------------------------- API


def make_client(settings, source_fake):
    app = create_app(settings, sources=source_fake, enrich_inline=True)
    client = TestClient(app)
    client.__enter__()
    set_owner_password(settings, BOOTSTRAP_PASSWORD)
    sign_in(client, BOOTSTRAP_PASSWORD)
    client.post("/api/auth/change-password",
                json={"current_password": BOOTSTRAP_PASSWORD, "new_password": NEW_PASSWORD})
    return client


@pytest.fixture
def online(settings):
    client = make_client(settings, sources())
    yield client
    client.__exit__(None, None, None)


@pytest.fixture
def offline(settings):
    client = make_client(settings, sources(enabled=False))
    yield client
    client.__exit__(None, None, None)


def log_session(client, terms, sentences=("Mis padres me extrañan mucho.", "Necesito la maleta.")):
    r = client.post("/api/study-sessions", json={
        "mode": "SELF_STUDY", "activity_type": "LISTENING", "duration_minutes": 10,
        "context_text": "Una canción", "terms": list(terms), "sentences": list(sentences),
    })
    assert r.status_code == 201, r.text
    return r.json()


def entry(client, headword):
    items = client.get("/api/bank", params={"limit": 200}).json()["items"]
    found = [i for i in items if i["headword"] == headword]
    assert found, f"{headword!r} not in {[i['headword'] for i in items]}"
    return found[0]


def test_logged_word_becomes_an_entry_with_meaning_forms_and_conjugation(online):
    log_session(online, ["extrañan", "te extrañan mucho", "maletas"])
    e = entry(online, "extrañar")
    assert e["kind"] == "WORD" and e["pos"] == "VERB" and e["forms_seen"] == ["extrañan"]
    assert e["translation"] == "to miss (someone or something)" and e["strength"] == "new"

    d = online.get(f"/api/bank/{e['id']}").json()
    assert d["forms"][0]["form"] == "extrañan"
    analysis = d["forms"][0]["analyses"][0]
    assert analysis["tense_label"] == "present" and analysis["who"] == "they / you all"
    present = next(r for r in d["conjugation"]["rows"] if r["tense"] == "pres")
    assert present["cells"]["3p"] == ["extrañan"] and present["cells"]["nos"] == ["extrañamos"]
    assert "extrañan" in d["conjugation"]["seen"]
    # Examples really use the verb, meaning-matching ones first; 'Extraño.' = 'Strange.' is dropped.
    es = [x["es"] for x in d["examples"]]
    assert "Extrañan Boston." in es and "Te extraño mucho." in es and "Extraño." not in es
    assert d["your_sentences"][0]["sentence_text"] == "Mis padres me extrañan mucho."
    assert [p["text"] for p in d["your_sentences"][0]["parts"] if p["hit"]] == ["extrañan"]
    assert [p["headword"] for p in d["phrases"]] == ["te extrañan mucho"]
    assert any("Wiktionary" in a for a in d["attribution"])


def test_phrase_entry_has_a_translation_and_links_its_words(online):
    log_session(online, ["te extrañan mucho", "poder", "viajar"])
    p = entry(online, "te extrañan mucho")
    assert p["kind"] == "PHRASE" and p["translation"] == "EN(te extrañan mucho)"
    d = online.get(f"/api/bank/{p['id']}").json()
    assert sorted(w["headword"] for w in d["words"]) == ["extrañar", "mucho"]
    assert d["conjugation"] is None
    assert any("Machine translation" in a for a in d["attribution"])


def test_inflected_noun_redirects_to_its_dictionary_form(online, raw_db):
    log_session(online, ["maletas", "poder", "viajar"])
    log_session(online, ["mis maletas", "comer", "dormir"])
    phrase = online.get(f"/api/bank/{entry(online, 'mis maletas')['id']}").json()
    assert phrase["breakdown"][1]["lemma"] == "maleta" and phrase["breakdown"][1]["translation"] == "suitcase"
    e = entry(online, "maleta")
    assert e["translation"] == "suitcase" and e["forms_seen"] == ["maletas"]
    assert "maletas" not in [i["headword"] for i in online.get("/api/bank").json()["items"]]
    log_session(online, ["maleta", "comer", "vivir"])  # the same entry, not a new one
    assert sum(i["headword"] == "maleta" for i in online.get("/api/bank").json()["items"]) == 1


def test_the_dictionary_corrects_a_noun_missing_from_the_everyday_list(online, raw_db, monkeypatch):
    monkeypatch.setattr("app.lexicon.everyday.RARELY_VERB", frozenset())
    log_session(online, ["la casa", "poder", "viajar"])
    d = online.get(f"/api/bank/{entry(online, 'la casa')['id']}").json()
    assert [w["headword"] for w in d["words"]] == ["casa"]
    assert "casar" not in [i["headword"] for i in online.get("/api/bank").json()["items"]]
    analysis = json.loads(raw_db.execute("SELECT analysis_json FROM bank_forms WHERE form = 'la casa'").fetchone()[0])
    assert analysis["words"][1]["pos"] == "Noun" and analysis["words"][1]["forms"] == []


def test_offline_bank_still_works_and_says_lookups_are_off(offline):
    log_session(offline, ["extrañan", "te extrañan mucho", "maletas"])
    e = entry(offline, "extrañar")
    assert e["lookup_status"] == "offline" and e["translation"] is None
    d = offline.get(f"/api/bank/{e['id']}").json()
    assert d["conjugation"]["rows"]  # local data needs no network
    assert entry(offline, "te extrañan mucho")["lookup_status"] == "offline"


def test_search_sort_and_filters(online):
    log_session(online, ["extrañan", "te extrañan mucho", "maletas"])
    by_form = online.get("/api/bank", params={"q": "extrañan"}).json()["items"]
    assert {i["headword"] for i in by_form} == {"extrañar", "te extrañan mucho"}
    by_meaning = online.get("/api/bank", params={"q": "suitcase"}).json()["items"]
    assert [i["headword"] for i in by_meaning] == ["maleta"]
    phrases = online.get("/api/bank", params={"kind": "PHRASE"}).json()
    assert phrases["total"] == 1
    alpha = [i["headword"] for i in online.get("/api/bank", params={"sort": "alpha"}).json()["items"]]
    assert alpha == sorted(alpha, key=str.casefold)


def test_learner_can_set_their_own_translation(online):
    log_session(online, ["extrañan", "poder", "viajar"])
    e = entry(online, "extrañar")
    d = online.patch(f"/api/bank/{e['id']}", json={"user_translation": "to miss someone", "note": "from the song"}).json()
    assert d["translation"] == "to miss someone" and d["note"] == "from the song"
    d = online.patch(f"/api/bank/{e['id']}", json={"user_translation": ""}).json()
    assert d["translation"] == "to miss (someone or something)"
    assert online.patch(f"/api/bank/{e['id']}", json={"bogus": 1}).status_code == 422
    assert online.get("/api/bank/9999").status_code == 404


def test_lookup_preview_before_saving(online):
    r = online.get("/api/lookup", params={"term": "te extrañan mucho"}).json()
    assert r["kind"] == "PHRASE" and r["translation"] == "EN(te extrañan mucho)"
    verb = r["words"][0]
    assert verb["lemma"] == "extrañar" and verb["translation"].startswith("to miss")
    assert verb["forms"][0]["summary"] == "ellos / ellas / ustedes · present"
    word = online.get("/api/lookup", params={"term": "maletas"}).json()["words"][0]
    assert word["translation"] == "suitcase"


def test_bank_requires_sign_in(client):
    assert client.get("/api/bank").status_code == 401
    assert client.get("/api/lookup", params={"term": "hola"}).status_code == 401


def test_terms_logged_before_the_bank_existed_are_backfilled(settings, verb_data_path):
    client = make_client(settings, sources(enabled=False))
    log_session(client, ["extrañan", "poder", "viajar"])
    client.__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("DELETE FROM bank_entries")  # as if saved by the Level 1 app
    client = make_client(settings, sources(enabled=False))
    try:
        headwords = {i["headword"] for i in client.get("/api/bank").json()["items"]}
        assert {"extrañar", "poder", "viajar"} <= headwords
    finally:
        client.__exit__(None, None, None)


def test_a_word_bank_failure_never_loses_the_session(online, monkeypatch, raw_db):
    from app.lexicon import bank

    def boom(*a, **k):
        raise RuntimeError("bug")

    monkeypatch.setattr(bank, "ingest_term", boom)
    log_session(online, ["extrañan", "poder", "viajar"])
    assert raw_db.execute("SELECT COUNT(*) FROM study_sessions").fetchone()[0] == 1
    assert raw_db.execute("SELECT COUNT(*) FROM bank_entries").fetchone()[0] == 0


def test_migration_keeps_existing_data(tmp_path):
    conn = db.connect(tmp_path / "m.db")
    for number, sql in enumerate(db.MIGRATIONS[:4], start=1):
        conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    conn.execute("INSERT INTO users (username, password_hash) VALUES ('owner', 'x')")
    conn.execute("INSERT INTO xp_events (user_id, source_type, source_id, base_xp, multiplier, awarded_xp, local_date)"
                 " VALUES (1, 'STUDY_SESSION', 1, 20, 1, 20, '2026-11-01')")
    conn.commit()
    assert db.migrate(conn) == len(db.MIGRATIONS)
    assert conn.execute("SELECT SUM(awarded_xp) FROM xp_events").fetchone()[0] == 20
    assert json.loads(conn.execute("SELECT '[]'").fetchone()[0]) == []


# ---------------------------------------------------------------- what people actually type

from app.lexicon.parse import parse_term  # noqa: E402


@pytest.mark.parametrize("text,spanish,meaning", [
    ("phrase: pero queriendo volver a la última vez - but, wanting to go back to the last time",
     "pero queriendo volver a la última vez", "but, wanting to go back to the last time"),
    ("extrañan = they miss", "extrañan", "they miss"),
    ("te extraño (I miss you)", "te extraño", "I miss you"),
    ("miss you - te extraño", "te extraño", "miss you"),
    ("pan - bread", "pan", "bread"),  # "bread" is also a form of brear
    ("palabra - word", "palabra", "word"),  # not the label "palabra:"
    ("Word: maletas — suitcases", "maletas", "suitcases"),
    ("kitchen = la cocina", "la cocina", "kitchen"),  # most English words aren't in the word list
    ("travel - viajar", "viajar", "travel"),
    ("gato - a cat", "gato", "a cat"),  # "a" is Spanish too
    ("mesa - regular table", "mesa", "regular table"),
    ("bar - café", "bar", "café"),
    ("¿qué tal?", "¿qué tal?", None),
    ("son", "son", None),
    ("the", "", "the"),
])
def test_labels_and_english_meanings_are_split_off(verbs, text, spanish, meaning):
    p = parse_term(text, verbs)
    assert (p.spanish, p.meaning) == (spanish, meaning)


def test_a_labelled_phrase_with_its_english_meaning_makes_no_english_entries(online):
    term = "phrase: pero queriendo volver a la última vez - but, wanting to go back to the last time"
    log_session(online, [term, "poder", "the"])
    heads = {i["headword"] for i in online.get("/api/bank", params={"limit": 200}).json()["items"]}
    assert "pero queriendo volver a la última vez" in heads and {"querer", "volver", "poder"} <= heads
    assert not heads & {"the", "back", "last", "go", "to", "wanting", "but"}
    assert not any("phrase:" in h or " - " in h for h in heads)
    p = entry(online, "pero queriendo volver a la última vez")
    assert p["translation"] == "but, wanting to go back to the last time"  # theirs, not a machine's
    d = online.get(f"/api/bank/{p['id']}").json()
    words = {w["surface"]: w for w in d["breakdown"]}
    assert words["queriendo"]["lemma"] == "querer" and words["queriendo"]["readings"][0]["tense"] == "ger"
    assert words["queriendo"]["entry_id"] and words["pero"]["translation"] == "but"
    assert words["la"]["pos"] == "FUNCTION"
    assert not any("Machine translation" in a for a in d["attribution"])  # the translation shown is theirs


def test_a_word_with_a_meaning_keeps_it_on_the_form(online):
    log_session(online, ["extrañan - they miss", "viajar - to travel", "poder"])
    d = online.get(f"/api/bank/{entry(online, 'extrañar')['id']}").json()
    assert d["forms"][0]["meaning"] == "they miss"
    assert d["user_translation"] is None  # "they miss" is the form, not the infinitive
    assert entry(online, "viajar")["translation"] == "to travel"


def _log(client, **extra):
    body = {"mode": "SELF_STUDY", "activity_type": "LISTENING", "duration_minutes": 10, "context_text": "x",
            "sentences": ["Uno."], **extra}
    return client.post("/api/study-sessions", json=body)


def test_a_meaning_given_apart_is_never_guessed_at(online):
    # On one line "once - eleven" reads backwards: once is English, eleven is a form of elevar.
    r = _log(online, terms=["once", "la lluvia", "te extraño"],
             meanings={"once": "eleven", "la lluvia": "rain", "te extraño": "I miss you"})
    assert r.status_code == 201
    assert r.json()["terms"] == ["once - eleven", "la lluvia - rain", "te extraño - I miss you"]
    assert entry(online, "once")["translation"] == "eleven"
    assert entry(online, "lluvia")["translation"] == "rain"  # the word, not the phrase "la lluvia"
    assert entry(online, "te extraño")["translation"] == "I miss you"
    heads = {i["headword"] for i in online.get("/api/bank", params={"limit": 200}).json()["items"]}
    assert not heads & {"elevar", "la lluvia", "eleven", "rain"}


def test_a_meaning_must_belong_to_a_term(online):
    assert _log(online, terms=["pan"], meanings={"queso": "cheese"}).status_code == 422
    assert _log(online, terms=["pan"], meanings={"pan": " "}).status_code == 422


def test_a_reread_keeps_the_meaning_given_apart(settings):
    client = make_client(settings, sources(enabled=False))
    assert _log(client, terms=["once"], meanings={"once": "eleven"}).status_code == 201
    with closing(db.connect(settings.db_path)) as conn:
        with conn:
            conn.execute("DELETE FROM bank_entries")
        assert bank.ingest_missing(conn, client.app.state.verbs) == 1
        bank.reparse_all(conn, client.app.state.verbs)
        assert [r[0] for r in conn.execute("SELECT user_translation FROM bank_entries")] == ["eleven"]


def test_a_phrase_can_be_saved_as_words_only(online):
    r = online.post("/api/study-sessions", json={
        "mode": "SELF_STUDY", "activity_type": "LISTENING", "duration_minutes": 10, "context_text": "x",
        "terms": ["te extrañan mucho", "poder", "viajar"], "sentences": ["Uno.", "Dos."],
        "words_only": ["te extrañan mucho"],
    })
    assert r.status_code == 201
    bank_ = online.get("/api/bank").json()
    assert bank_["counts"] == {"WORD": 4, "PHRASE": 0}
    assert "extrañar" in {i["headword"] for i in bank_["items"]}
    bad = online.post("/api/study-sessions", json={
        "mode": "SELF_STUDY", "activity_type": "LISTENING", "duration_minutes": 10, "context_text": "x",
        "terms": ["a b", "poder", "viajar"], "sentences": ["Uno.", "Dos."], "words_only": ["not a term"]})
    assert bad.status_code == 422


def test_the_preview_warns_about_english(online):
    r = online.get("/api/lookup", params={"term": "the"}).json()
    assert r["english_only"] is True
    r = online.get("/api/lookup", params={"term": "extrañan - they miss"}).json()
    assert r["meaning"] == "they miss" and r["words"][0]["lemma"] == "extrañar"


def test_startup_repairs_terms_saved_before_parsing(settings):
    """The owner's real case: English words from a labelled phrase had become entries."""
    client = make_client(settings, sources(enabled=False))
    term = "phrase: pero queriendo volver a la última vez - but, wanting to go back to the last time"
    log_session(client, [term, "poder", "viajar"])
    client.__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn, conn:
        # Recreate the old, wrong state: the whole raw text as one phrase, plus English word entries.
        cid = conn.execute("SELECT concept_id FROM study_terms WHERE original_text = ?", (term,)).fetchone()[0]
        conn.execute("DELETE FROM bank_entry_concepts WHERE concept_id = ?", (cid,))
        conn.execute("INSERT INTO bank_entries (user_id, concept_id, kind, phrase_text) VALUES (1, ?, 'PHRASE', ?)",
                     (cid, term.casefold()))
        conn.execute("INSERT INTO bank_entry_concepts VALUES (last_insert_rowid(), ?, 'TERM')", (cid,))
        for w in ("the", "back", "go"):
            conn.execute("INSERT OR IGNORE INTO lexemes (language_code, lemma) VALUES ('es', ?)", (w,))
            conn.execute("INSERT OR IGNORE INTO concepts (language_code, token, category) VALUES ('es', ?, 'LEMMA')", (w,))
            conn.execute("INSERT INTO bank_entries (user_id, concept_id, kind, lexeme_id) SELECT 1, c.id, 'WORD', l.id"
                         " FROM concepts c, lexemes l WHERE c.token = ? AND c.category = 'LEMMA' AND l.lemma = ?", (w, w))
            conn.execute("INSERT INTO bank_entry_concepts SELECT last_insert_rowid(), ?, 'IN_PHRASE'", (cid,))
        conn.execute("INSERT OR IGNORE INTO pending_jobs VALUES ('reparse_word_bank')")
    client = make_client(settings, sources(enabled=False))
    try:
        heads = {i["headword"] for i in client.get("/api/bank", params={"limit": 200}).json()["items"]}
        assert "pero queriendo volver a la última vez" in heads and "querer" in heads
        assert not heads & {"the", "back", "go"} and term.casefold() not in heads
        with closing(db.connect(settings.db_path)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM pending_jobs").fetchone()[0] == 0
    finally:
        client.__exit__(None, None, None)


@pytest.mark.parametrize("form,lemma", [
    ("eres", "ser"), ("era", "ser"), ("haciendo", "hacer"), ("veo", "ver"), ("creo", "creer"), ("siento", "sentir"),
    ("fui", "ir"), ("ven", "venir"), ("sé", "saber"), ("crea", "crear"), ("sentado", "sentar"),
    ("salgo", "salir"), ("sale", "salir"), ("vengo", "venir"), ("venga", "venir"), ("sea", "ser"), ("vive", "vivir"),
    ("vivo", "vivir"), ("podemos", "poder"), ("vende", "vender"), ("consume", "consumir"), ("podar", "podar"),
])
def test_a_shared_form_is_read_as_the_verb_people_mean(verbs, form, lemma):
    assert analyze(form, verbs).head.lemma == lemma


@pytest.mark.parametrize("form,meaning,verb", [
    ("vengo", "I avenge", "vengar"), ("vengo", "I come", "venir"), ("vende", "he bandages", "vendar"),
    ("podamos", "we prune", "podar"), ("podemos", "we can", "poder"), ("vendo", "I sell", "vender"),
])
def test_a_meaning_can_only_be_one_of_two_verbs(verbs, form, meaning, verb):
    assert analyze(form, verbs, meaning).head.lemma == verb


@pytest.mark.parametrize("text,meaning,verb", [
    ("tarde", None, None), ("más tarde", None, None), ("las cosas", None, None), ("la casa", None, None),
    ("trabajo", None, None), ("trabajo", "work", None), ("trabajo", "I work", "trabajar"), ("la casa", "marries her", "casar"),
    ("yo trabajo", None, "trabajar"), ("trabajo en casa", None, "trabajar"), ("mucho trabajo", None, None),
    ("te cuento", None, "contar"), ("la cuento", None, "contar"), ("los cuentos", None, None),
    ("he estado", None, "estar"), ("como", None, None), ("como", "I eat", "comer"),
    ("es lo justo", None, "ser"),
    ("si no fuera por ti", None, "ser"), ("quiero que viaje conmigo", None, "querer viajar"), ("fuera de casa", None, None),
    ("suelo comer", None, "soler comer"), ("no traje dinero", None, "traer"), ("el suelo", None, None), ("suelo", None, None),
    ("la limpio", None, "limpiar"), ("la mano", None, None),
    ("se la compra", None, "comprar"), ("él la ayuda", None, "ayudar"), ("la ayuda", None, None),
    ("para", "to, for", None), ("para", "to stop", "parar"), ("nada", "it's nothing", None), ("nada", "you're welcome", None),
    ("agua", None, None), ("mis amigos", None, None), ("así", None, None), ("yo así", None, None), ("dos meses", None, None),
    ("animales", None, None), ("regreso", None, "regresar"),
    ("vino tinto", None, None), ("vino", None, None), ("él vino tarde", None, "venir"), ("vino tarde", None, "venir"),
    ("compra nueva", None, None), ("compra nuevo", None, "comprar"), ("trabajo duro", None, "trabajar"),
    ("nada", "he swims", "nadar"), ("la una", "it's one o'clock", None), ("trabajo", "I'm working", "trabajar"),
])
def test_a_word_that_could_be_a_verb_is_read_by_what_is_around_it(verbs, text, meaning, verb):
    assert [w.lemma for w in analyze(text, verbs, meaning).words if w.pos == "VERB"] == (verb or "").split()


@pytest.mark.parametrize("text,meaning,verb", [
    ("fue bueno", None, "ser"), ("fue muy difícil", None, "ser"), ("fue el mejor día", None, "ser"), ("si fuera rico", None, "ser"),
    ("si yo fuera tú", None, "ser"), ("fuimos amigos", None, "ser"), ("fue así", "it was like that", "ser"),
    ("fui", None, "ir"), ("fui", "I was", "ser"), ("fui", "I went", "ir"), ("fue", "it was", "ser"),
    ("fui a casa", None, "ir"), ("fue al cine", None, "ir"), ("se fue", None, "ir"), ("me fui temprano", None, "ir"),
    ("fue muy lejos", None, "ir"), ("fuimos juntos", None, "ir"), ("fueron en tren", None, "ir"), ("fui ayer", None, "ir"),
    ("fuera de casa", None, None),
])
def test_ser_and_ir_are_told_apart_by_meaning_then_by_what_follows(verbs, text, meaning, verb):
    assert [w.lemma for w in analyze(text, verbs, meaning).words if w.pos == "VERB"] == ([verb] if verb else [])


@pytest.mark.parametrize("text,meaning,verb", [
    ("fui a Madrid", "I've been to Madrid", "ir"), ("me fui", "I was leaving", "ir"), ("se fue", "he was gone", "ir"),
    ("me fue imposible", "it was impossible for me", "ser"), ("fue a las tres", "it was at three", "ser"),
    ("fue rápidamente a casa", None, "ir"), ("fue realmente bueno", None, "ser"), ("fue así", None, "ser"), ("que fuera conmigo", None, "ir"),
])
def test_leaving_and_having_been_somewhere_are_ir(verbs, text, meaning, verb):
    assert [w.lemma for w in analyze(text, verbs, meaning).words if w.pos == "VERB"] == [verb]


@pytest.mark.parametrize("text,meaning,verb", [
    ("que te mejores", None, "mejorar"), ("mejores", "you get better", "mejorar"), ("mejores", None, None),
    ("los mejores", None, None), ("mejores amigos", None, None), ("no pares", None, "parar"), ("dos pares", None, None),
    ("espero que funciones", None, "funcionar"), ("las funciones", None, None), ("los valores", None, None),
    ("te luces", None, "lucir"), ("luces bien", None, "lucir"), ("las luces", None, None),
    ("completa la frase", None, "completar"), ("la frase completa", None, None), ("arma un plan", None, "armar"),
    ("un arma", None, None), ("informe a su jefe", None, "informar"), ("informe médico", None, None),
    ("ha significado mucho", None, "significar"), ("el significado", None, None), ("limpio la casa", None, "limpiar"),
    ("cosa el lunes", None, None), ("más tarde el perro", None, None),
    ("¿cuánto dura?", None, "durar"), ("dura mucho", None, "durar"), ("está dura", None, None), ("dura", None, None),
    ("no molesta", None, "molestar"), ("firme aquí", None, "firmar"), ("completa esto", None, "completar"),
    ("está limpio el cuarto", None, None), ("está completa la lista", None, None), ("qué seria la situación", None, None),
    ("tranquilo mi amor", None, None),
    ("pescados", None, None), ("los pescados", None, None),
])
def test_everyday_words_are_still_verbs_where_only_a_verb_fits(verbs, text, meaning, verb):
    found = [w.lemma for w in analyze(text, verbs, meaning).words if w.pos == "VERB" and w.lemma not in ("esperar", "estar")]
    assert found == ([verb] if verb else [])


def test_startup_moves_ser_out_of_ir(settings, monkeypatch):
    client = make_client(settings, sources(enabled=False))
    monkeypatch.setattr("app.lexicon.analyze._ser_or_ir", lambda *_: "ir")  # as it was read before
    add(client, "fue bueno", "fui a casa")
    client.__exit__(None, None, None)
    monkeypatch.undo()
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO pending_jobs VALUES ('regroup_forms')")
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        forms = {tuple(r) for r in conn.execute(
            "SELECT l.lemma, f.form FROM bank_forms f JOIN bank_entries e ON e.id = f.bank_entry_id"
            " JOIN lexemes l ON l.id = e.lexeme_id")}
        assert {("ser", "fue"), ("ir", "fui")} <= forms and ("ir", "fue") not in forms


def test_a_repaired_word_keeps_its_answers_but_not_the_meaning_of_ir(settings, monkeypatch):
    client = make_client(settings, sources(enabled=False))
    monkeypatch.setattr("app.lexicon.analyze._ser_or_ir", lambda *_: "ir")
    add(client, "fue bueno")
    client.__exit__(None, None, None)
    monkeypatch.undo()
    with closing(db.connect(settings.db_path)) as conn, conn:
        ir = conn.execute("SELECT e.id, e.user_id, e.concept_id FROM bank_entries e JOIN lexemes l ON l.id = e.lexeme_id"
                          " WHERE l.lemma = 'ir'").fetchone()
        conn.execute("UPDATE bank_entries SET user_translation = 'to go', hits = 1 WHERE id = ?", (ir["id"],))
        quiz = conn.execute("INSERT INTO assessments (user_id, language_code, status) VALUES (?, 'es', 'GRADED')",
                            (ir["user_id"],)).lastrowid
        item = conn.execute("INSERT INTO assessment_items (assessment_id, bank_entry_id, prompt, expected_criteria_json)"
                            " VALUES (?, ?, 'fue', '{}')", (quiz, ir["id"])).lastrowid
        conn.execute("INSERT INTO concept_evidence (concept_id, assessment_item_id, evidence_type, outcome, modality,"
                     " assistance_level) VALUES (?, ?, 'ASSESSMENT', 'HIT', 'READING', 'UNASSISTED')", (ir["concept_id"], item))
        conn.execute("INSERT OR IGNORE INTO pending_jobs VALUES ('regroup_forms')")
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        row = conn.execute("SELECT l.lemma, e.user_translation, e.hits, (SELECT COUNT(*) FROM concept_evidence c"
                           " WHERE c.concept_id = e.concept_id) AS answers FROM bank_entries e"
                           " JOIN lexemes l ON l.id = e.lexeme_id WHERE l.lemma IN ('ser', 'ir')").fetchall()
        assert [tuple(r) for r in row] == [("ser", None, 1, 1)]


def test_startup_moves_everyday_words_out_of_the_verbs(settings, monkeypatch):
    client = make_client(settings, sources(enabled=False))
    monkeypatch.setattr("app.lexicon.everyday.RARELY_VERB", frozenset())  # as they were read before
    monkeypatch.setattr("app.lexicon.everyday.OFTEN_VERB", frozenset())
    add(client, "más tarde", "trabajo", "yo trabajo", "trabajar")
    client.__exit__(None, None, None)
    monkeypatch.undo()
    find = "SELECT e.* FROM bank_entries e JOIN lexemes l ON l.id = e.lexeme_id WHERE l.lemma = ?"
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("UPDATE bank_entries SET misses = 2, box = 1, last_outcome = 'MISS', last_tested_at = '2026-12-01T00:00:00Z',"
                     " due_at = '2026-12-02T00:00:00Z' WHERE id = ?", (conn.execute(find, ("tardar",)).fetchone()["id"],))
        conn.execute("INSERT OR IGNORE INTO pending_jobs VALUES ('regroup_forms')")
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        tarde = conn.execute(find, ("tarde",)).fetchone()
        assert (tarde["misses"], tarde["box"], tarde["last_outcome"], tarde["due_at"]) == (2, 1, "MISS", "2026-12-02T00:00:00Z")
        assert conn.execute(find, ("tardar",)).fetchone() is None
        # "trabajo" is the noun, "yo trabajo" still the verb: each keeps the places it was logged.
        places = {lemma: {r[0] for r in conn.execute(
            "SELECT c.token FROM bank_entry_concepts b JOIN concepts c ON c.id = b.concept_id WHERE b.bank_entry_id = ?",
            (conn.execute(find, (lemma,)).fetchone()["id"],))} for lemma in ("trabajo", "trabajar")}
        assert places == {"trabajo": {"trabajo"}, "trabajar": {"yo trabajo", "trabajar"}}


def test_startup_moves_forms_from_a_rare_verb_to_the_real_one(settings, monkeypatch):
    client = make_client(settings, sources(enabled=False))
    monkeypatch.setattr("app.lexicon.verbs._RARE", frozenset())  # as it was read before
    monkeypatch.setattr("app.lexicon.verbs._USUALLY", {})
    add(client, "ser", "que eres mía", "haciendo", "sentado", "siento")
    client.__exit__(None, None, None)
    monkeypatch.undo()
    with closing(db.connect(settings.db_path)) as conn, conn:
        def entry_of(lemma):
            return conn.execute("SELECT e.* FROM bank_entries e JOIN lexemes l ON l.id = e.lexeme_id WHERE l.lemma = ?",
                                (lemma,)).fetchone()
        wrong = entry_of("erar")["id"]
        conn.execute("UPDATE bank_entries SET hits = 2, user_translation = 'you are' WHERE id = ?", (wrong,))
        conn.execute("UPDATE bank_entries SET misses = 1 WHERE id = ?", (entry_of("ser")["id"],))
        conn.execute("INSERT INTO assessments (user_id, language_code, status) VALUES (1, 'es', 'GENERATED')")
        conn.execute("INSERT INTO assessment_items (assessment_id, prompt, expected_criteria_json, bank_entry_id)"
                     " VALUES (last_insert_rowid(), 'x', '{}', ?)", (wrong,))
        conn.execute("INSERT OR IGNORE INTO pending_jobs VALUES ('regroup_forms')")
    client = make_client(settings, sources(enabled=False))
    client.__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        ser = entry_of("ser")
        assert (ser["hits"], ser["misses"], ser["user_translation"]) == (2, 1, "you are")
        assert entry_of("erar") is None and entry_of("hacendar") is None and entry_of("hacer")
        assert [r[0] for r in conn.execute("SELECT bank_entry_id FROM assessment_items")] == [ser["id"]]
        by_verb = {tuple(r) for r in conn.execute(
            "SELECT l.lemma, f.form FROM bank_forms f JOIN bank_entries e ON e.id = f.bank_entry_id"
            " JOIN lexemes l ON l.id = e.lexeme_id")}
        assert {("ser", "ser"), ("ser", "eres"), ("sentar", "sentado"), ("sentir", "siento")} <= by_verb
        assert ("sentar", "siento") not in by_verb
        phrase = conn.execute("SELECT f.analysis_json FROM bank_forms f JOIN bank_entries e ON e.id = f.bank_entry_id"
                              " WHERE e.kind = 'PHRASE'").fetchone()[0]
        assert [w["lemma"] for w in json.loads(phrase)["words"]][1] == "ser"
        assert conn.execute("SELECT COUNT(*) FROM pending_jobs").fetchone()[0] == 0
        assert bank.regroup_forms(conn, client.app.state.verbs) == 0


def _as_before(settings, filed):
    """A word bank as the last version left it: each (logged, form, verb, meaning) filed under the verb."""
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    now = "2026-12-01T00:00:00Z"
    with closing(db.connect(settings.db_path)) as conn, conn:
        for logged, form, verb, meaning in filed:
            entry_id = bank.ensure_word_entry(conn, 1, bank.ensure_lexeme(conn, verb, "VERB"), now)
            bank._form(conn, entry_id, form, {"surface": form, "lemma": verb, "pos": "VERB",
                                              **({"meaning": meaning} if meaning else {})}, now)
            bank._link(conn, entry_id, bank._concept(conn, bank.MANUAL_CATEGORY, logged), "TERM")
        conn.execute("INSERT OR IGNORE INTO pending_jobs VALUES ('regroup_forms')")


def _forms(conn):
    return {tuple(r) for r in conn.execute(
        "SELECT l.lemma, f.form FROM bank_forms f JOIN bank_entries e ON e.id = f.bank_entry_id"
        " JOIN lexemes l ON l.id = e.lexeme_id")}


def test_the_repair_goes_by_what_the_learner_meant(settings, verbs):
    _as_before(settings, [
        ("tarde", "tarde", "tardar", "late"), ("trabajar", "trabajar", "trabajar", None),
        ("trabajo", "trabajo", "trabajar", None), ("como", "como", "comer", None), ("para", "para", "parar", "he stops")])
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("UPDATE bank_entries SET user_translation = 'to work' WHERE lexeme_id ="
                     " (SELECT id FROM lexemes WHERE lemma = 'trabajar')")
        ids = bank.ingest_term(conn, verbs, 1, bank._concept(conn, bank.MANUAL_CATEGORY, "la casa"), "la casa",
                               meaning="marries her")
        assert ids
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        assert {("tarde", "tarde"), ("trabajo", "trabajo"), ("trabajar", "trabajar"), ("como", "como"),
                ("parar", "para"), ("casar", "casa")} == _forms(conn)
        assert conn.execute("SELECT e.user_translation FROM bank_entries e JOIN lexemes l ON l.id = e.lexeme_id"
                            " WHERE l.lemma = 'tarde'").fetchone()[0] == "late"
        phrase = conn.execute("SELECT f.analysis_json FROM bank_forms f JOIN bank_entries e ON e.id = f.bank_entry_id"
                              " WHERE e.kind = 'PHRASE'").fetchone()[0]
        assert json.loads(phrase)["words"][1]["lemma"] == "casar"


def test_a_noun_does_not_take_over_what_the_infinitive_means(settings):
    _as_before(settings, [("trabajo", "trabajo", "trabajar", None)])
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("UPDATE bank_entries SET user_translation = 'to work'")
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        assert _forms(conn) == {("trabajo", "trabajo")}
        assert conn.execute("SELECT user_translation FROM bank_entries").fetchone()[0] is None


def test_the_repair_waits_for_the_verb_tables(settings, tmp_path):
    _as_before(settings, [("tarde", "tarde", "tardar", None)])
    make_client(replace(settings, verb_data_path=tmp_path / "none.db"), sources(enabled=False)).__exit__(None, None, None)
    make_client(settings, sources(enabled=False)).__exit__(None, None, None)
    with closing(db.connect(settings.db_path)) as conn:
        assert _forms(conn) == {("tarde", "tarde")}


def test_a_shared_form_opens_the_word_it_is_in_that_sentence(online):
    _log(online, terms=["trabajo", "yo trabajo"], sentences=["Tengo mucho trabajo.", "Yo trabajo aquí."])
    noun, verb = entry(online, "trabajo")["id"], entry(online, "trabajar")["id"]
    linked = [[p.get("entry_id") for p in s if p["text"] == "trabajo"] for s in _day(online)["sentences"]]
    assert linked[0] == [noun]
    online.post("/api/study-sessions", json={"mode": "SELF_STUDY", "activity_type": "READING", "duration_minutes": 5,
                                             "terms": ["poder"], "sentences": ["Hoy trabajo aquí."]})
    assert [p.get("entry_id") for p in _day(online)["sentences"][0] if p["text"] == "trabajo"] == [verb]


# ---------------------------------------------------------------- adding words by hand


def add(client, *terms):
    r = client.post("/api/bank", json={"terms": list(terms)})
    assert r.status_code == 201, r.text
    return r.json()


def test_forms_added_by_hand_join_one_dictionary_entry(online):
    first = add(online, "quiero")
    assert first["added"][0]["headword"] == "querer" and first["added"][0]["merged"] is False
    again = add(online, "quieres")
    assert again["added"][0] == {**again["added"][0], "headword": "querer", "typed": "quieres", "merged": True}
    words = online.get("/api/bank", params={"kind": "WORD"}).json()
    assert [i["headword"] for i in words["items"]] == ["querer"]
    e = words["items"][0]
    assert sorted(e["forms_seen"]) == ["quieres", "quiero"] and e["added_manually"] is True and e["strength"] == "new"
    d = online.get(f"/api/bank/{e['id']}").json()
    assert d["conjugation"] and set(d["conjugation"]["seen"]) == {"quiero", "quieres"}
    assert d["sessions_count"] == 0


def test_adding_by_hand_reads_terms_like_a_study_session(online):
    out = add(online, "te extraño - I miss you", "the", "la maleta - suitcase")
    assert [a["headword"] for a in out["added"]] == ["te extraño", "maleta"]  # an article + noun is the word
    assert entry(online, "maleta")["translation"] == "suitcase"
    assert out["added"][0]["kind"] == "PHRASE" and out["added"][0]["words"] == 1
    assert [s["text"] for s in out["skipped"]] == ["the"] and "English" in out["skipped"][0]["skipped"]
    phrase = entry(online, "te extraño")
    assert phrase["translation"] == "I miss you"
    assert entry(online, "extrañar")["added_manually"] is False  # a word inside a phrase, not added on its own
    assert online.post("/api/bank", json={"terms": []}).status_code == 422
    assert online.post("/api/bank", json={"terms": ["x" * 101]}).status_code == 422


def test_adding_pays_no_xp(online):
    add(online, "quiero", "maleta")
    assert online.get("/api/progress").json()["total_xp"] == 0


def test_deleting_a_session_never_removes_a_hand_added_word(online):
    add(online, "quiero")
    s = log_session(online, ["quieres", "viajar", "comer"])
    assert online.delete(f"/api/study-sessions/{s['id']}").status_code == 200
    heads = [i["headword"] for i in online.get("/api/bank").json()["items"]]
    assert heads == ["querer"]


def test_only_hand_added_entries_can_be_removed(online):
    log_session(online, ["viajar", "comer", "vivir"])
    add(online, "quiero", "te extraño")
    assert online.delete(f"/api/bank/{entry(online, 'viajar')['id']}").status_code == 409
    assert online.delete(f"/api/bank/{entry(online, 'querer')['id']}").status_code == 204
    assert online.delete(f"/api/bank/{entry(online, 'te extraño')['id']}").status_code == 204
    heads = [i["headword"] for i in online.get("/api/bank", params={"limit": 200}).json()["items"]]
    assert sorted(heads) == ["comer", "viajar", "vivir"]  # the phrase took its word along
    assert online.delete("/api/bank/99999").status_code == 404


def test_hand_added_words_sort_by_when_they_were_added(online, raw_db):
    log_session(online, ["viajar", "comer", "vivir"])
    raw_db.execute("UPDATE study_sessions SET created_at = '2020-01-01T00:00:00Z'")
    raw_db.commit()
    add(online, "quiero")
    heads = [i["headword"] for i in online.get("/api/bank").json()["items"]]
    assert heads[0] == "querer" and sorted(heads[1:]) == ["comer", "viajar", "vivir"]


# ---------------------------------------------------------------- one entry per lemma: search and forms


def test_search_by_any_form_finds_the_infinitive_and_says_which_form(online):
    log_session(online, ["quiero", "viajar", "comer"], sentences=("Quiero viajar.", "¿Quieres ir?"))
    hit = online.get("/api/bank", params={"q": "quiero"}).json()["items"]
    assert [(i["headword"], i["matched_form"]) for i in hit] == [("querer", "quiero")]
    # Never logged, but a form of a verb in the bank.
    hit = online.get("/api/bank", params={"q": "quieren"}).json()["items"]
    assert [(i["headword"], i["matched_form"]) for i in hit] == [("querer", "quieren")]
    # Searching the headword or a meaning has nothing to highlight.
    assert online.get("/api/bank", params={"q": "querer"}).json()["items"][0]["matched_form"] is None
    assert online.get("/api/bank").json()["items"][0]["matched_form"] is None


def test_each_form_lists_the_sentences_that_use_it(online):
    log_session(online, ["quiero", "quieres", "viajar"], sentences=("Quiero viajar.", "¿Quieres ir?", "Yo te quiero."))
    d = online.get(f"/api/bank/{entry(online, 'querer')['id']}").json()
    by_form = {f["form"]: [s["es"] for s in f["sentences"]] for f in d["forms"]}
    assert by_form["quiero"] == ["Quiero viajar.", "Yo te quiero."]
    assert by_form["quieres"] == ["¿Quieres ir?"]
    assert all(s["source"] == "YOURS" for f in d["forms"] for s in f["sentences"])


# ---------------------------------------------------------------- notebook


def test_the_meaning_tells_a_noun_from_a_verb(online):
    _log(online, terms=["la casa", "la extraño"], meanings={"la casa": "house", "la extraño": "I miss her"})
    assert entry(online, "casa")["translation"] == "house"
    assert entry(online, "la extraño")["translation"] == "I miss her"
    heads = {i["headword"] for i in online.get("/api/bank").json()["items"]}
    assert heads == {"casa", "la extraño", "extrañar"}
    seen = online.get("/api/lookup", params={"term": "la casa", "meaning": "house"}).json()
    assert seen["kind"] == "WORD" and seen["words"][0]["lemma"] == "casa"


def test_common_english_words_are_not_rare_verb_forms(online):
    assert online.get("/api/lookup", params={"term": "bread"}).json()["english_only"] is True


def test_the_notebook_picks_kept_words_out_of_a_sentence(online, raw_db):
    _log(online, terms=["te extraño", "maletas"], meanings={"te extraño": "I miss you"},
         sentences=["¡Te extraño, mamá! 🧳 ¿Y mis maletas?", "Mis padres me extrañan."], context_text="")
    page = online.get("/api/notebook").json()
    assert page["total"] == 1
    day = page["items"][0]
    first, second = day["sentences"]
    assert "".join(p["text"] for p in first) == "¡Te extraño, mamá! 🧳 ¿Y mis maletas?"
    ids = {h: entry(online, h)["id"] for h in ("te extraño", "extrañar", "maleta")}
    assert [(p["text"], p["entry_id"], p["lit"]) for p in first if "entry_id" in p] == [
        ("Te extraño", ids["te extraño"], False), ("maletas", ids["maleta"], False)]
    assert [(p["text"], p["entry_id"]) for p in second if "entry_id" in p] == [("extrañan", ids["extrañar"])]
    assert [(w["text"], w["meaning"], w["entry_id"]) for w in day["words"]] == [
        ("te extraño", "I miss you", ids["te extraño"]), ("maletas", "suitcase", ids["maleta"])]
    with raw_db:
        raw_db.execute("UPDATE bank_entries SET hits = 1, last_outcome = 'HIT' WHERE id = ?", (ids["maleta"],))
    lit = [p["text"] for p in online.get("/api/notebook").json()["items"][0]["sentences"][0] if p.get("lit")]
    assert lit == ["maletas"]


def test_the_notebook_is_searched_without_accents(online):
    _log(online, terms=["te extraño"], meanings={"te extraño": "I miss you"}, sentences=["Te extraño."], context_text="A call home")
    _log(online, terms=["poder"], sentences=["No puedo dormir."])
    for q in ("extrano", "miss you", "CALL"):
        assert online.get("/api/notebook", params={"q": q}).json()["total"] == 1, q
    assert online.get("/api/notebook", params={"q": "zzz"}).json() == {"total": 0, "items": []}
    assert {i["headword"] for i in online.get("/api/bank", params={"q": "extrano"}).json()["items"]} == {"extrañar", "te extraño"}


def test_each_word_brings_a_sentence_of_the_learners(online):
    _log(online, terms=["poder", "viajar"], sentences=["No puedo dormir."])
    assert entry(online, "poder")["sentence"] == "No puedo dormir."
    assert entry(online, "viajar")["sentence"] is None


def _day(client):
    return client.get("/api/notebook").json()["items"][0]


def test_a_saved_entry_can_be_corrected(online):
    _log(online, terms=["te extraño", "quisiera", "poder"], meanings={"te extraño": "I love you", "quisiera": "I want"},
         sentences=["Te extrano.", "Otra."])
    day = _day(online)
    words = {w["text"]: w for w in day["words"]}
    edits = [{"term_id": words[t]["term_id"], "entry_id": words[t]["entry_id"], "meaning": m}
             for t, m in (("te extraño", "I miss you"), ("quisiera", "I would like"))]
    r = online.patch(f"/api/study-sessions/{day['id']}",
                     json={"sentences": ["Te extraño."], "context_text": "A call", "meanings": edits})
    assert r.status_code == 200 and r.json()["sentences"] == ["Te extraño."] and r.json()["context_text"] == "A call"
    assert {w["text"]: w["meaning"] for w in _day(online)["words"]} | {"poder": None} == {
        "te extraño": "I miss you", "quisiera": "I would like", "poder": None}
    assert entry(online, "te extraño")["translation"] == "I miss you"
    querer = online.get(f"/api/bank/{entry(online, 'querer')['id']}").json()
    assert querer["user_translation"] is None and querer["forms"][0]["meaning"] == "I would like"  # the form's, not querer's


def test_a_meaning_changed_on_the_word_page_shows_in_the_notebook(online):
    _log(online, terms=["te extraño"], meanings={"te extraño": "I love you"})
    online.patch(f"/api/bank/{entry(online, 'te extraño')['id']}", json={"user_translation": "I miss you"})
    assert _day(online)["words"][0]["meaning"] == "I miss you"


@pytest.mark.parametrize("correct", ["notebook", "word page"])
def test_a_corrected_meaning_leaves_nothing_of_the_old_one(online, correct):
    _log(online, terms=["poder"], meanings={"poder": "can opener"})
    word, day = entry(online, "poder"), _day(online)
    if correct == "notebook":
        online.patch(f"/api/study-sessions/{day['id']}", json={"meanings": [
            {"term_id": day["words"][0]["term_id"], "entry_id": word["id"], "meaning": "to be able"}]})
    else:
        online.patch(f"/api/bank/{word['id']}", json={"user_translation": "to be able"})
    assert "can opener" not in online.get(f"/api/bank/{word['id']}").text
    assert _day(online)["words"][0]["meaning"] == "to be able"


def _correct(client, text, new, meaning=None, status=200):
    day = _day(client)
    word = next(w for w in day["words"] if w["text"] == text)
    body = {"terms": [{"term_id": word["term_id"], "text": new}]}
    if meaning is not None:
        body["meanings"] = [{"term_id": word["term_id"], "entry_id": word["entry_id"], "meaning": meaning}]
    r = client.patch(f"/api/study-sessions/{day['id']}", json=body)
    assert r.status_code == status, r.text
    return r


def _heads(client):
    return {i["headword"] for i in client.get("/api/bank", params={"limit": 200}).json()["items"]}


def test_a_misspelled_word_can_be_corrected_and_keeps_its_history(online, raw_db):
    _log(online, terms=["malleta", "poder"], meanings={"malleta": "suitcase"})
    before = online.get("/api/progress").json()["total_xp"]
    with raw_db:
        raw_db.execute("UPDATE bank_entries SET hits = 2, misses = 1, box = 3, last_outcome = 'HIT', due_at = '2027-01-01T00:00:00Z',"
                       " last_tested_at = '2026-12-01T00:00:00Z' WHERE id = ?", (entry(online, "malleta")["id"],))
    _correct(online, "malleta", "maleta")
    assert _heads(online) == {"maleta", "poder"}
    assert [(w["text"], w["meaning"]) for w in _day(online)["words"]][0] == ("maleta", "suitcase")
    row = raw_db.execute("SELECT * FROM bank_entries WHERE id = ?", (entry(online, "maleta")["id"],)).fetchone()
    assert (row["hits"], row["misses"], row["box"], row["due_at"]) == (2, 1, 3, "2027-01-01T00:00:00Z")
    assert online.get("/api/progress").json()["total_xp"] == before


def test_a_corrected_phrase_takes_its_words_along(online):
    _log(online, terms=["te estrano"], meanings={"te estrano": "I miss you"})
    _correct(online, "te estrano", "te extraño")
    assert _heads(online) == {"te extraño", "extrañar"}
    assert entry(online, "te extraño")["translation"] == "I miss you"


def test_a_word_logged_elsewhere_stays_as_it_was(online, raw_db):
    _log(online, terms=["pero"], meanings={"pero": "but"})
    _log(online, terms=["pero"])
    with raw_db:
        raw_db.execute("UPDATE bank_entries SET hits = 4 WHERE id = ?", (entry(online, "pero")["id"],))
    _correct(online, "pero", "perro", meaning="dog")
    assert _heads(online) == {"pero", "perro"}
    assert entry(online, "pero")["translation"] == "but" and entry(online, "perro")["translation"] == "dog"
    hits = dict(raw_db.execute("SELECT l.lemma, e.hits FROM bank_entries e JOIN lexemes l ON l.id = e.lexeme_id").fetchall())
    assert hits == {"pero": 4, "perro": 0}


def test_a_corrected_form_leaves_the_forms_met(online):
    _log(online, terms=["quieres"])
    _log(online, terms=["quiero"], meanings={"quiero": "I want"})
    _correct(online, "quiero", "quisiera", meaning="I would like")
    forms = online.get(f"/api/bank/{entry(online, 'querer')['id']}").json()["forms"]
    assert {f["form"]: f["meaning"] for f in forms} == {"quieres": None, "quisiera": "I would like"}


@pytest.mark.parametrize("logged,meaning", [("I would like", None), ("he wanted", "I would like")])
def test_a_corrected_form_never_gives_its_meaning_to_the_infinitive(online, logged, meaning):
    _log(online, terms=["quisera"], meanings={"quisera": logged})
    _correct(online, "quisera", "quisiera", meaning=meaning)
    querer = online.get(f"/api/bank/{entry(online, 'querer')['id']}").json()
    assert querer["user_translation"] is None and [f["meaning"] for f in querer["forms"]] == ["I would like"]


def _practise(raw_db, headword, hits):
    with raw_db:
        raw_db.execute("UPDATE bank_entries SET hits = ?, box = 3, last_outcome = 'HIT', last_tested_at = '2026-12-01T00:00:00Z'"
                       " WHERE id IN (SELECT e.id FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id"
                       " WHERE COALESCE(l.lemma, e.phrase_text) = ?)", (hits, headword))


def _history(raw_db):
    return {r[0]: (r[1], r[2]) for r in raw_db.execute(
        "SELECT COALESCE(l.lemma, e.phrase_text), e.hits, e.box FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id")}


def test_history_survives_the_dictionary_finding_the_singular(online, raw_db):
    _log(online, terms=["malleta"], meanings={"malleta": "suitcase"})
    _practise(raw_db, "malleta", 4)
    _correct(online, "malleta", "maletas")
    assert _history(raw_db) == {"maleta": (4, 3)}


@pytest.mark.parametrize("new,meaning", [("?", "suitcase"), ("123", "")])
def test_a_correction_without_words_is_refused_and_loses_nothing(online, raw_db, new, meaning):
    _log(online, terms=["maleta"])
    _practise(raw_db, "maleta", 5)
    _correct(online, "maleta", new, meaning=meaning, status=422)
    assert _history(raw_db) == {"maleta": (5, 3)}


@pytest.mark.parametrize("old,new,practised,kept", [
    ("malleta", "hacer la maleta", {"malleta": 7}, {"hacer la maleta": 7}),
    ("te extraño", "extraño", {"te extraño": 7}, {"extrañar": 7}),
    ("buenas dias", "buenos días", {"buenas dias": 2, "buenas": 3, "dias": 4}, {"buenos días": 2, "buenos": 3, "días": 4}),
])
def test_history_follows_a_correction_that_changes_the_words(online, raw_db, old, new, practised, kept):
    _log(online, terms=[old], meanings={old: "a meaning"})
    for headword, hits in practised.items():
        _practise(raw_db, headword, hits)
    _correct(online, old, new)
    history = _history(raw_db)
    assert {k: history[k][0] for k in kept} == kept and sum(h for h, _ in history.values()) == sum(kept.values())


def test_clearing_a_meaning_leaves_the_one_another_session_gave(online):
    _log(online, terms=["maleta"], meanings={"maleta": "my case"})
    _log(online, terms=["malleta"], meanings={"malleta": "x"})
    _correct(online, "malleta", "maleta", meaning="")
    assert entry(online, "maleta")["translation"] == "my case"


def test_a_meaning_typed_after_the_word_is_read_as_one(online):
    _log(online, terms=["malleta"], meanings={"malleta": "bag"})
    _correct(online, "malleta", "maleta - suitcase")
    assert _heads(online) == {"maleta"} and [(w["text"], w["meaning"]) for w in _day(online)["words"]] == [("maleta", "suitcase")]


def test_a_term_saved_as_words_only_stays_that_way(online):
    _log(online, terms=["te extraño"], words_only=["te extraño"])
    text = _day(online)["words"][0]["text"]
    _correct(online, text, "te extrañé")
    assert _heads(online) == {"extrañar"}


def _patch_terms(client, edits):
    day = _day(client)
    ids = {w["text"]: w["term_id"] for w in day["words"]}
    r = client.patch(f"/api/study-sessions/{day['id']}", json={"terms": [{"term_id": ids[a], "text": b} for a, b in edits]})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("order", [1, -1])
def test_history_survives_correcting_a_word_and_its_phrase_together(online, raw_db, order):
    _log(online, terms=["malleta", "hacer la malleta"], meanings={"malleta": "suitcase", "hacer la malleta": "to pack"})
    _practise(raw_db, "malleta", 4)
    _practise(raw_db, "hacer la malleta", 2)
    _patch_terms(online, [("malleta", "maleta"), ("hacer la malleta", "hacer la maleta")][::order])
    assert _history(raw_db) == {"maleta": (4, 3), "hacer la maleta": (2, 3), "hacer": (0, 0)}


def test_a_misspelled_word_joins_the_right_one_already_in_the_bank(online, raw_db):
    _log(online, terms=["maleta"])
    _log(online, terms=["hacer la malleta"], meanings={"hacer la malleta": "to pack"})
    _practise(raw_db, "malleta", 6)
    _correct(online, "hacer la malleta", "hacer la maleta")
    assert _history(raw_db)["maleta"] == (6, 3)


def test_a_misspelling_never_practised_leaves_the_due_date_alone(online, raw_db):
    _log(online, terms=["maleta"])
    with raw_db:
        raw_db.execute("UPDATE bank_entries SET due_at = '2026-01-01T00:00:00Z'")
    _log(online, terms=["hacer la malleta"], meanings={"hacer la malleta": "to pack"})
    _correct(online, "hacer la malleta", "hacer la maleta")
    row = raw_db.execute("SELECT due_at FROM bank_entries WHERE id = ?", (entry(online, "maleta")["id"],)).fetchone()
    assert row["due_at"] == "2026-01-01T00:00:00Z"


@pytest.mark.parametrize("old,new,practised,kept", [
    ("hacer la malleta", "maleta", {"hacer la malleta": 5, "malleta": 7}, {"maleta": 12}),
    ("te estrano", "extraño", {"te estrano": 7, "estrano": 2}, {"extrañar": 9}),
    ("pocco a pocco", "de poco a poco", {"pocco a pocco": 1, "pocco": 5}, {"de poco a poco": 1, "poco": 5}),
    ("kiero kieres", "quiero quieres", {"kiero": 3, "kieres": 4}, {"querer": 7}),
    ("quiero kiero", "quieres quiero", {"querer": 3, "kiero": 4}, {"querer": 7}),
    ("dias buenas", "buenos días", {"dias": 4, "buenas": 3}, {"días": 4, "buenos": 3}),
    ("hacer la malleta", "hacer la cama", {"hacer": 1, "malleta": 7}, {"hacer": 1, "cama": 7}),
    ("casa cara", "casa barata", {"cara": 6}, {"barata": 6}),
    ("peso pezo", "peso piso", {"pezo": 6}, {"piso": 6}),
])
def test_each_word_of_a_phrase_passes_its_history_to_the_right_one(online, raw_db, old, new, practised, kept):
    _log(online, terms=[old], meanings={old: "a meaning"})
    for headword, hits in practised.items():
        _practise(raw_db, headword, hits)
    _correct(online, old, new)
    assert {k: v[0] for k, v in _history(raw_db).items() if v[0]} == kept


@pytest.mark.parametrize("old,meant,new,meaning", [
    ("la compra", "the purchase", "hacer la compra", "to do the shopping"),
    ("la casa", "the house", "limpiar la casa", "to clean the house"),
])
def test_a_noun_with_its_article_can_become_a_phrase(online, old, meant, new, meaning):
    _log(online, terms=[old], meanings={old: meant})
    _correct(online, old, new, meaning=meaning)
    assert [(w["text"], w["meaning"]) for w in _day(online)["words"]] == [(new, meaning)]
    assert entry(online, new)["kind"] == "PHRASE" and entry(online, new.split()[0])["translation"] != meaning


def test_a_noun_that_is_also_an_infinitive_can_become_a_phrase(online):
    _log(online, terms=["poder", "el poder"], meanings={"poder": "to be able", "el poder": "the power"})
    _correct(online, "el poder", "tener el poder", meaning="to have the power")
    assert entry(online, "tener el poder")["translation"] == "to have the power"
    assert entry(online, "tener")["translation"] != "to have the power"


@pytest.mark.parametrize("old,new,meaning,shown", [
    ("ojo: cuidaddo", "ojo: cuidado", None, "logged"),
    ("bueno - puess nada", "bueno - pues nada", None, "logged"),
    ("ojo: cuidaddo", "ojo: cuidado", "watch out", "watch out"),
    ("bueno pues nada", "bueno - pues nada", None, "logged"),
])
def test_spanish_with_a_colon_or_dash_stays_whole(online, old, new, meaning, shown):
    _log(online, terms=[old], meanings={old: "logged"})
    _correct(online, old, new, meaning=meaning)
    assert [(w["text"], w["meaning"]) for w in _day(online)["words"]] == [(new, shown)]


@pytest.mark.parametrize("old,new", [("la maleta", "maleta"), ("maleta", "la maleta")])
def test_clearing_a_meaning_only_this_entry_gave_clears_it(online, old, new):
    _log(online, terms=[old], meanings={old: "my case"})
    _correct(online, old, new, meaning="")
    assert entry(online, "maleta")["translation"] != "my case" and _day(online)["words"][0]["meaning"] != "my case"


def test_clearing_a_meaning_leaves_the_one_set_on_the_word_page(online):
    _log(online, terms=["hacer la maleta"], meanings={"hacer la maleta": "to pack"})
    online.patch(f"/api/bank/{entry(online, 'maleta')['id']}", json={"user_translation": "my case"})
    _log(online, terms=["malleta"], meanings={"malleta": "x"})
    _correct(online, "malleta", "maleta", meaning="")
    assert entry(online, "maleta")["translation"] == "my case"


def test_clearing_a_meaning_leaves_the_one_given_by_hand(online):
    online.post("/api/bank", json={"terms": ["maleta - my case"]})
    _log(online, terms=["malleta"], meanings={"malleta": "x"})
    _correct(online, "malleta", "maleta", meaning="")
    assert entry(online, "maleta")["translation"] == "my case"


def test_a_corrected_term_must_make_sense(online):
    _log(online, terms=["poder", "viajar"])
    assert "already" in _correct(online, "poder", "Viajar", status=422).json()["detail"]
    assert "English" in _correct(online, "poder", "the bread", status=422).json()["detail"]
    _correct(online, "poder", " ", status=422)
    assert [w["text"] for w in _day(online)["words"]] == ["poder", "viajar"] and _heads(online) == {"poder", "viajar"}
    older = _day(online)["words"][0]["term_id"]
    _log(online, terms=["hablar"])
    r = online.patch(f"/api/study-sessions/{_day(online)['id']}", json={"terms": [{"term_id": older, "text": "comer"}]})
    assert r.status_code == 404


def test_a_correction_must_fit_its_entry(online):
    _log(online, terms=["poder"])
    _log(online, terms=["viajar"])
    newest, older = online.get("/api/notebook").json()["items"]
    url = f"/api/study-sessions/{newest['id']}"
    other = {k: older["words"][0][k] for k in ("term_id", "entry_id")}
    assert online.patch(url, json={"context_text": "changed", "meanings": [{**other, "meaning": "x"}]}).status_code == 404
    assert _day(online)["context_text"] == "x"  # nothing half saved
    assert online.patch(url, json={"sentences": []}).status_code == 422
    assert online.patch(url, json={"sentences": ["Uno.", "Dos."]}).status_code == 422
    assert online.patch("/api/study-sessions/9999", json={}).status_code == 404

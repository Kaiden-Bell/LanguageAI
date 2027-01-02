#!/usr/bin/env python3
"""Look up the demo's sample words once and save the answers in app/demo_words.json.

Run it after changing the words in app/demo_sample.py. Words already saved aren't looked up again. Only the
Spanish words are sent, to Wiktionary and Tatoeba.

Anyone can add to both sites, and these answers are shown to the public and used in quizzes. So read what it
prints, and add anything crude, grim or badly translated to the lists below. Then run it again.
"""

import json
import re
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import db, demo_sample  # noqa: E402
from app.config import Settings  # noqa: E402
from app.lexicon.sources import ATTRIBUTION, LexiconSources  # noqa: E402
from app.lexicon.verbs import VerbData  # noqa: E402


CRUDE = re.compile(r"penis|testicle|balls|make out|knock someone|whore|sex", re.I)
# Shorter sentences are mostly a lone verb, which could mean several things.
MIN_WORDS = 4
UNWANTED = re.compile(
    r"cáncer|vomit|explot|asilo|murió|morí|morir|mueras|muert|mat[aóé]|en paz|sufr|guerra|arma|pistola|golpe"
    r"|no import|robo|robó|ladrón|odio|fracaso|pierdo|apesta|sucio|tonto|cerda|\bcaca|rapó|tartamud|a esa chica"
    r"|alcohol|cerveza|borrach|\bbeb[oi]\b|dios|satan|satán|ganesha|ángel|barrios (pobres|bajos)|banear"
    r"|\b9(11|88)\b", re.I)
BAD_SENTENCES = {
    # Mistakes in the Spanish
    "Baile con un amigo.", "Me duela la cabeza.", "Lleven nos con ustedes.", "Estás distorcionando la historia.",
    "Ambos empezaron a reirse.",
    # Translations that say something else
    "No la ha olvidado.", "Soy mayor que tú.", "Nos duele la cabeza.", "Llegué ayer a Tokio.", "Su hermano es mayor.",
    "Siempre es culpa tuya.", "Ella es mi corazón.", "Me quema la cabeza.", "Pasó la última semana.",
    "Tom tiene un hermano.", "Tom necesita un descanso.",
    # Regional, slang or gloomy
    "Creé en vos mismo.", "¿Te podés el número de tu prima?", "La meta es soñar a tu oponente.",
    "Se cayó y quedó soñado.", "Este tarro tiene las cenizas.", "Vive de migas, nada más.",
}


def curate(source: str, body):
    if source == "TATOEBA":
        return [s for s in body if len(s["es"].split()) >= MIN_WORDS and s["es"] not in BAD_SENTENCES
                and not UNWANTED.search(s["es"])]
    for entry in body["entries"]:
        entry["senses"] = [s for s in entry["senses"] if not CRUDE.search(s["gloss"])]
        for sense in entry["senses"]:
            sense["examples"] = [x for x in sense["examples"] if x["es"] not in BAD_SENTENCES
                                 and not UNWANTED.search(x["es"]) and len(x["es"].split()) >= MIN_WORDS]
    return body


class Gentle(LexiconSources):
    def _get(self, source, url, params=None):
        time.sleep(0.4)
        if source == "TATOEBA":
            params = {**params, "word_count": f"{MIN_WORDS}-9"}
        return super()._get(source, url, params)

    def translate(self, phrase):
        return None  # the sample learner gives every phrase its meaning


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sample.db"
        if not demo_sample.WORDS_PATH.exists():
            demo_sample.WORDS_PATH.write_text('{"lookups": []}')
        sources = Gentle(True, 15.0)
        demo_sample._SavedWords = lambda: sources
        demo_sample.build(path, VerbData(Settings.verb_data_path), datetime.now(timezone.utc), timezone.utc)
        with closing(db.connect(path)) as conn:
            rows = conn.execute("SELECT source, key, status, body_json FROM lookup_cache"
                                " WHERE source IN ('WIKTIONARY', 'TATOEBA') ORDER BY source, key").fetchall()
            used = {r["lemma"] for r in conn.execute("SELECT lemma FROM lexemes")}
    failed = [r["key"] for r in rows if r["status"] == "error"]
    if failed:
        sys.exit(f"error: could not look up {', '.join(failed)}. Try again.")
    out = {"licences": [ATTRIBUTION["WIKTIONARY"], ATTRIBUTION["TATOEBA"]],
           "lookups": [{"source": r["source"], "key": r["key"], "body": curate(r["source"], json.loads(r["body_json"]))}
                       for r in rows if r["status"] == "ok" and r["key"] in used]}
    demo_sample.WORDS_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for w in out["lookups"]:
        shown = [s["es"] + " = " + s["en"] for s in w["body"]] if w["source"] == "TATOEBA" else [
            s["gloss"] for e in w["body"]["entries"] for s in e["senses"]]
        print(f"{w['key']}: {' / '.join(shown)}")
    print(f"Saved {len(out['lookups'])} lookups to {demo_sample.WORDS_PATH}")


if __name__ == "__main__":
    main()

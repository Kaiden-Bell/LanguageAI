"""Which verb forms are irregular: worked out by building the regular form and comparing how the two sound.

A stem or ending that changes counts (quiero, tuve, hecho). A spelling that only keeps the sound does not
(busqué, llegué, cojo, leyó), and neither does a written accent (envío).
"""

import re
import unicodedata

_SUBJUNCTIVE = {"ar": dict(yo="e", tu="es", vos="es", **{"3s": "e", "3p": "en"}, nos="emos", vosotros="eis"),
                "er": dict(yo="a", tu="as", vos="as", **{"3s": "a", "3p": "an"}, nos="amos", vosotros="ais")}
_SUBJUNCTIVE["ir"] = _SUBJUNCTIVE["er"]


def _endings(*six: str) -> dict[str, str]:
    """yo, tú, él, nosotros, vosotros, ellos. Vos is tú's unless the tense says otherwise."""
    yo, tu, he, we, you, they = six
    return {"yo": yo, "tu": tu, "vos": tu, "3s": he, "nos": we, "vosotros": you, "3p": they}


_STEM = {
    "ar": {"pres": {**_endings("o", "as", "a", "amos", "ais", "an"), "vos": "as"},
           "pret": _endings("e", "aste", "o", "amos", "asteis", "aron"),
           "impf": _endings("aba", "abas", "aba", "abamos", "abais", "aban"),
           "subj_impf": _endings("ara", "aras", "ara", "aramos", "arais", "aran"),
           "subj_impf_se": _endings("ase", "ases", "ase", "asemos", "aseis", "asen")},
    "er": {"pres": {**_endings("o", "es", "e", "emos", "eis", "en"), "vos": "es"}},
    "ir": {"pres": {**_endings("o", "es", "e", "imos", "is", "en"), "vos": "is"}},
}
for _group in ("er", "ir"):
    _STEM[_group] |= {
        "pret": _endings("i", "iste", "io", "imos", "isteis", "ieron"),
        "impf": _endings("ia", "ias", "ia", "iamos", "iais", "ian"),
        "subj_impf": _endings("iera", "ieras", "iera", "ieramos", "ierais", "ieran"),
        "subj_impf_se": _endings("iese", "ieses", "iese", "iesemos", "ieseis", "iesen")}
for _group, _tenses in _STEM.items():
    _tenses["subj_pres"] = _tenses["imp_neg"] = _SUBJUNCTIVE[_group]
    _tenses["imp_aff"] = {**_SUBJUNCTIVE[_group], "tu": _tenses["pres"]["3s"], "vos": _group[0], "vosotros": f"{_group[0]}d"}
# These go on the whole infinitive.
_INFINITIVE = {"fut": _endings("e", "as", "a", "emos", "eis", "an"),
               "cond": _endings("ia", "ias", "ia", "iamos", "iais", "ian")}


def _strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def _sound(form: str) -> str:
    """The form as it sounds, near enough to compare two spellings of one verb."""
    form = form.casefold().replace("gü", "gw")
    form = _strip_accents(form.replace("ñ", "N"))
    form = re.sub(r"qu(?=[ei])", "k", form)
    form = re.sub(r"gu(?=[ei])", "G", form)
    form = re.sub(r"c(?=[ei])|z", "T", form)
    form = re.sub(r"g(?=[ei])", "j", form)
    form = form.replace("c", "k").replace("G", "g").replace("gw", "gu")
    form = re.sub(r"(?<=[aeou])i(?=[aeou])", "y", form)  # leió, leyó
    return re.sub(r"(N|ll)i(?=[aeo])", r"\1", form)  # gruñió, gruñó


def _expected(infinitive: str, tense: str, person: str | None) -> str | None:
    kept = infinitive.casefold().replace("ñ", "N").replace("ü", "U")  # these two change the sound
    plain = _strip_accents(kept).replace("N", "ñ").replace("U", "ü")
    group = plain[-2:]
    if group not in _STEM:
        return None
    if tense == "ger":
        ending = "ando" if group == "ar" else "iendo"
    elif tense == "part":
        ending = "ado" if group == "ar" else "ido"
    elif tense in _INFINITIVE:
        ending = group + _INFINITIVE[tense][person]
    else:
        ending = _STEM[group].get(tense, {}).get(person)
    if ending is None:
        return None
    joined = _sound(plain)[:-2] + ending
    joined = re.sub(r"(?<=[aeou])i(?=[aeou])", "y", joined)
    return re.sub(r"(N|ll)i(?=[aeo])", r"\1", joined)


def is_irregular(infinitive: str, tense: str, person: str | None, form: str) -> bool:
    expected = _expected(infinitive, tense, person)
    return expected is not None and _sound(form.removeprefix("no ")) != expected

"""Local, deterministic analysis of a term the learner typed. No network, a few milliseconds.

    analyze("extrañan")          -> WORD, extrañar, present · ellos/ellas/ustedes
    analyze("te extrañan mucho") -> PHRASE with words te (function), extrañar (verb), mucho

Verbs are recognised from the generated verb tables (exact forms, including irregulars). Other words
keep their surface form as the lemma until the dictionary lookup refines it (maletas -> maleta).
"""

import re
import unicodedata
from dataclasses import dataclass, field

from .english import is_english_word
from .everyday import DAYS, NEVER_VERB, is_not_the_verb
from .grammar_terms import CLITICS, FUNCTION_WORDS
from .verbs import ONLY_MEANS, FormMatch, VerbData

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)

# A verb reading is implausible straight after these ("el viaje", "mi casa"). La/lo/los/las are left
# out on purpose: they are also object pronouns ("la extraño" = I miss her).
_DETERMINERS = frozenset(
    "el un una unos unas mi mis tu tus su sus nuestro nuestra nuestros nuestras vuestro vuestra "
    "este esta estos estas ese esa esos esas aquel aquella aquellos aquellas del al".split()
)
_ACCENTED = str.maketrans("áéíóú", "aeiou")


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def cut(text: str, targets: set[tuple[str, ...]]) -> list[dict]:
    """The text in pieces, those that are one of the targets (as tokens) marked. Joined, they give it back."""
    text = unicodedata.normalize("NFC", text)
    spans = [m.span() for m in _WORD.finditer(text)]
    words = [text[a:b].casefold() for a, b in spans]
    sizes = sorted({len(t) for t in targets if t}, reverse=True)
    out: list[dict] = []
    at = i = 0
    while i < len(spans):
        n = next((n for n in sizes if tuple(words[i:i + n]) in targets), 0)
        if n:
            start, end = spans[i][0], spans[i + n - 1][1]
            out += [{"text": text[at:start], "hit": False}] if start > at else []
            out.append({"text": text[start:end], "hit": True})
            at = end
        i += n or 1
    return out + ([{"text": text[at:], "hit": False}] if at < len(text) else [])


def tokens(text: str) -> list[str]:
    return _WORD.findall(normalize(text))


@dataclass
class WordAnalysis:
    surface: str
    lemma: str
    pos: str | None  # 'VERB', 'FUNCTION', 'ENGLISH', or None until the dictionary says
    forms: list[FormMatch] = field(default_factory=list)
    clitics: list[str] = field(default_factory=list)  # pronouns attached to the verb (extrañarte -> te)
    alternatives: list[str] = field(default_factory=list)  # other infinitives the form could belong to

    @property
    def is_content(self) -> bool:
        return self.pos not in ("FUNCTION", "ENGLISH")

    def to_json(self) -> dict:
        return {
            "surface": self.surface, "lemma": self.lemma, "pos": self.pos,
            "forms": [{"tense": f.tense, "person": f.person} for f in self.forms],
            "clitics": self.clitics, "alternatives": self.alternatives,
        }


@dataclass
class TermAnalysis:
    text: str
    kind: str  # 'WORD' | 'PHRASE'
    words: list[WordAnalysis]

    @property
    def content_words(self) -> list[WordAnalysis]:
        return [w for w in self.words if w.is_content]

    @property
    def head(self) -> WordAnalysis | None:
        """The word a single-word term is about."""
        return self.words[0] if self.kind == "WORD" and self.words else None


def _strip_clitics(word: str, verbs: VerbData) -> tuple[list[FormMatch], list[str]]:
    """extrañarte -> extrañar + te; dímelo -> di + me, lo. Only infinitives, gerunds and commands take them."""
    for n in (2, 1):
        for combo in _clitic_suffixes(word, n):
            base = word[: -len("".join(combo))]
            if len(base) < 2:
                continue
            for candidate in dict.fromkeys((base, base.translate(_ACCENTED))):
                found = [m for m in verbs.matches(candidate) if m.tense in ("inf", "ger", "imp_aff")]
                if found:
                    return found, list(combo)
    return [], []


def _clitic_suffixes(word: str, n: int):
    if n == 1:
        for c in CLITICS:
            if word.endswith(c):
                yield (c,)
        return
    for second in CLITICS:
        if word.endswith(second):
            for first in CLITICS:
                if word[: -len(second)].endswith(first):
                    yield (first, second)


# Ser and ir share "fue", "fui", "fuera" and the rest. What follows usually tells them apart.
_WAS = frozenset("was were be been is are am being wasn weren".split())
_WENT = frozenset("go goes going gone went left leave".split())
_REFLEXIVE = frozenset("me te se nos os".split())
_LEFT = {("me", "fui"), ("te", "fuiste"), ("nos", "fuimos"), ("os", "fuisteis")}  # irse, whatever the meaning says
_INTRODUCES = frozenset("el la los las lo un una unos unas mi mis tu tus su sus nuestro nuestra nuestros nuestras este esta "
                        "estos estas ese esa esos esas muy tan más menos que quien cuando donde como "
                        "yo tú vos él ella usted nosotros nosotras vosotros vosotras ellos ellas ustedes".split())
_HOW_WHERE_WHEN = frozenset("ayer hoy anoche anteayer bien mal lejos cerca allí allá ahí aquí acá solo sola solos solas juntos "
                            "juntas temprano tarde pronto rápido despacio directo directamente después antes luego entonces "
                            "también tampoco siempre nunca ya todos todas arriba abajo fuera dentro "
                            "conmigo contigo consigo".split())


def _ser_or_ir(word: str, before: list[str], after: list[str], meaning: str) -> str:
    """Ir unless something says otherwise: alone, "fui" is usually "I went"."""
    said = tokens(meaning)
    english = set(said)
    if before and (before[-1] == "se" or (before[-1], word) in _LEFT):
        return "ir"
    if english & {"going", "leaving"} or ("been", "to") in zip(said, said[1:]):
        return "ir"  # "I was leaving", "I've been to Madrid"
    if bool(english & _WAS) != bool(english & _WENT):
        return "ser" if english & _WAS else "ir"
    if before and before[-1] in _REFLEXIVE:
        return "ir"  # "me fue bien"
    if not after:
        return "ir"
    if after[0].endswith("mente"):
        after = after[1:] or ["ahí"]  # "fue realmente bueno", "fue rápidamente a casa"
    following = after[0]
    if following == "por":
        return "ser" if "si" in before[-2:] else "ir"  # "si no fuera por ti": if it weren't for you
    if following in _INTRODUCES:
        if following in ("muy", "tan", "más", "menos"):
            return "ir" if after[1:2] and after[1] in _HOW_WHERE_WHEN else "ser"
        return "ir" if after[1:2] and after[1] in DAYS else "ser"  # "fue el lunes" could be either
    if following in FUNCTION_WORDS or following in _HOW_WHERE_WHEN or following.endswith(("ando", "iendo")):
        return "ir"
    return "ser"  # an adjective or a noun: "fue bueno"


def _analyze_word(word: str, before: list[str], after: list[str], in_phrase: bool, verbs: VerbData, as_verb: bool,
                  meaning: str = "") -> WordAnalysis:
    if word in FUNCTION_WORDS and not as_verb:
        return WordAnalysis(word, word, "FUNCTION")
    if is_english_word(word, verbs):
        return WordAnalysis(word, word, "ENGLISH")  # kept as context, never a word to learn
    previous = before[-1] if before else None
    matches = [] if previous in _DETERMINERS else verbs.matches(word)
    clitics: list[str] = []
    if not matches and previous not in _DETERMINERS and len(word) > 4:
        matches, clitics = _strip_clitics(word, verbs)
    if not matches:
        return WordAnalysis(word, word, "FUNCTION" if word in FUNCTION_WORDS else None)
    infinitives = list(dict.fromkeys(m.infinitive for m in matches))
    if word in NEVER_VERB:
        return WordAnalysis(word, word, None, alternatives=infinitives)
    if not as_verb and is_not_the_verb(
            word, before, after, in_phrase, {m.tense for m in matches}):
        return WordAnalysis(word, word, None, alternatives=infinitives)
    if not clitics and {"ser", "ir"} <= set(infinitives):
        likely = _ser_or_ir(word, before, after, meaning)
        infinitives.sort(key=lambda verb: verb != likely)
    if len(infinitives) > 1 and meaning:
        said = set(tokens(meaning))
        infinitives.sort(key=lambda verb: not said & ONLY_MEANS.get(verb, frozenset()))
    lemma = infinitives[0]
    return WordAnalysis(
        surface=word, lemma=lemma, pos="VERB",
        forms=[m for m in matches if m.infinitive == lemma],
        clitics=clitics, alternatives=infinitives[1:],
    )


# "la compra": these also stand before a noun, so the learner's meaning is what tells the two apart.
_ALSO_PRONOUNS = frozenset(("la", "los", "las"))
_SUBJECTS = frozenset("i you he she it we they".split())
_OBJECTS = frozenset("me you him her it us them".split())
_BE = frozenset("m s re am is are".split())
# "to stop" is a verb. "to, for" and "to the" are not.
_TO_VERB = re.compile(r"\s*to\s+(?!(?:the|a|an|for|from|me|you|him|her|it|us|them)\b)\w", re.IGNORECASE)


def _means_a_verb(meaning: str, with_object: bool) -> bool:
    english = tokens(meaning)
    if not english:
        return False
    if english[0] in _SUBJECTS:
        if len(english) == 1:
            return False
        if english[1] not in _BE:
            return True
        # "I'm working", but not "it's nothing" or "it's one o'clock".
        return len(english) > 2 and english[2].endswith("ing") and not english[2].endswith("thing")
    return bool(_TO_VERB.match(meaning)) or (
        with_object and english[0] not in ("the", "a", "an") and bool(_OBJECTS & set(english)))


def analyze(text: str, verbs: VerbData, meaning: str | None = None) -> TermAnalysis:
    """The learner's own meaning, when there is one, settles a word that could be a verb or a noun:
    "trabajo" is work, but "I work" makes it a form of trabajar."""
    words = tokens(text)
    kind = "PHRASE" if len(words) > 1 else "WORD"
    one_word = kind == "WORD" or (len(words) == 2 and words[0] in _ALSO_PRONOUNS)
    as_verb = one_word and _means_a_verb(meaning or "", with_object=kind == "PHRASE")
    out = [_analyze_word(word, words[:i], words[i + 1:], kind == "PHRASE", verbs, as_verb and word not in _ALSO_PRONOUNS,
                         meaning or "")
           for i, word in enumerate(words)]
    if meaning and kind == "PHRASE" and one_word and not as_verb:
        _read_as_noun(out[1])
    return TermAnalysis(normalize(text), kind, out)


def _read_as_noun(word: WordAnalysis) -> None:
    """"la casa" could be "marries her". A meaning with nobody in it ("house") settles it: a noun."""
    could_be = all(f.tense in ("pres", "imp_aff") and f.person in ("3s", "3p", "tu") for f in word.forms)
    if word.pos == "VERB" and could_be and not word.clitics:
        word.lemma, word.pos, word.forms, word.alternatives = word.surface, None, [], []


def strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def plain(text: str) -> str:
    """For searching: "extrano" finds extraño."""
    return strip_accents(normalize(text))

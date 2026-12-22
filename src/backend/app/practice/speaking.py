"""Scoring a recorded answer from the speech service's analysis (src/speech/engine.py). Rules only,
no model: the expected sentence is known, so every judgement can be made from measurements.

Three measures, all shown to the learner:
* pronunciation: pronunciada's calibrated probability that each word was acceptable. It decides.
* accuracy: share of the expected words found, in order, in Whisper's transcript.
* fluency: timing from voice activity (onset, pauses, pace). Shown, never counted yet: there is no
  data to set fair thresholds from.

The thresholds are a first guess, to be tuned on real recordings (speech_attempts keeps them).
"""

from ..assessment.feedback import Evidence, ItemFeedback
from . import check

# The target words (the word or phrase being practised) decide the concept's outcome.
HIT_PROB = 0.80
PARTIAL_PROB = 0.50
# Whisper may mishear a learner's accent; one slip in a five-word sentence still allows a HIT.
HIT_ACCURACY = 0.80
PARTIAL_ACCURACY = 0.50
# A non-target word below this gets a "watch ..." note even when the answer is a HIT.
WEAK_WORD_PROB = 0.50

# What a learner can act on, for the sounds Spanish learners most often miss. Others are named in IPA.
SOUND_HINTS = {
    "r": "the rolled rr", "ɾ": "the single-tap r", "x": "the j sound", "θ": "the Spain z / soft c",
    "ʝ": "the y / ll sound", "ʎ": "the ll sound", "ɲ": "the ñ", "tʃ": "the ch", "β": "the soft b / v",
    "ð": "the soft d", "ɣ": "the soft g", "b": "the b / v", "d": "the d", "g": "the g", "w": "the u glide",
    "j": "the i glide", "a": "the vowel a", "e": "the vowel e", "i": "the vowel i", "o": "the vowel o",
    "u": "the vowel u", "s": "the s", "l": "the l", "n": "the n", "m": "the m", "p": "the p", "t": "the t",
    "k": "the k sound", "f": "the f",
}

# The recording can't be scored fairly: ask again rather than mark the learner down.
RETRY_ISSUES = {
    "too_quiet": "That was too quiet to score. Move closer to the microphone and try again.",
    "mostly_silence": "We barely heard you. Try again, a little louder.",
}
NO_SPEECH = "We didn't hear you. Check your microphone and try again."


def retry_reason(analysis: dict) -> str | None:
    """A message asking for another recording, or None when the analysis can be scored."""
    if analysis.get("no_speech") or not (analysis.get("transcript") or "").strip():
        return NO_SPEECH
    issues = (analysis.get("pronunciation") or {}).get("issues") or []
    return next((RETRY_ISSUES[i] for i in issues if i in RETRY_ISSUES), None)


def _hint(ipa: str) -> str:
    return SOUND_HINTS.get(ipa, f"the /{ipa}/ sound")


def _weak_phones(word: dict, limit: int = 2) -> list[str]:
    phones = sorted((p for p in word.get("phones") or [] if p["prob"] < HIT_PROB), key=lambda p: p["prob"])
    return list(dict.fromkeys(p["ipa"] for p in phones))[:limit]


def score_read_aloud(expected: str, token: str, targets: list[str], analysis: dict) -> ItemFeedback:
    """The outcome and feedback, plus the measurements to show (ItemFeedback.speech).
    targets: the sentence's words (normalized tokens) that belong to the concept being practised."""
    transcript = analysis.get("transcript") or ""
    accuracy = round(check.word_overlap(transcript, expected), 3)
    pron = analysis.get("pronunciation") or {}
    words = [{**w, "weak": _weak_phones(w)} for w in pron.get("words") or []]
    wanted = {check.plain(t) for t in targets}
    target_words = [w for w in words if check.plain(w["text"]) in wanted]
    if target_words:
        target_prob = min(w["prob"] for w in target_words)
        target_skipped = any(w.get("omitted") for w in target_words)
    else:  # the scorer split the sentence differently: judge by the whole sentence
        target_prob = pron.get("prob", 0.0)
        target_skipped = False

    if target_skipped:
        outcome, issue = "MISS", "skipped"
    elif target_prob >= HIT_PROB and accuracy >= HIT_ACCURACY:
        outcome, issue = "HIT", "none"
    elif target_prob >= PARTIAL_PROB and accuracy >= PARTIAL_ACCURACY:
        outcome, issue = "PARTIAL", "pronunciation" if target_prob < HIT_PROB else "words"
    else:
        outcome, issue = "MISS", "pronunciation" if accuracy >= PARTIAL_ACCURACY else "words"

    return ItemFeedback(
        feedback=_feedback(outcome, expected, transcript, accuracy, words, target_words),
        evidence=[Evidence(concept_token=token, outcome=outcome, issue=issue)],
        answer=expected,
        speech={
            "transcript": transcript,
            "accuracy": accuracy,
            "score": pron.get("prob"),
            "target_score": round(target_prob, 3),
            "fluency": pron.get("fluency"),
            "targets": [w["text"] for w in target_words],
            "words": [{k: w.get(k) for k in ("text", "prob", "score", "omitted", "weak", "phones")} for w in words],
            "timing": analysis.get("timing") or {},
            "duration_ms": analysis.get("duration_ms"),
            "issues": pron.get("issues") or [],
        },
    )


def _feedback(outcome: str, expected: str, transcript: str, accuracy: float, words: list[dict],
              target_words: list[dict]) -> str:
    skipped = [w["text"] for w in words if w.get("omitted")]
    weak = sorted((w for w in words if not w.get("omitted") and w["prob"] < HIT_PROB), key=lambda w: w["prob"])
    parts = []
    if outcome == "HIT":
        parts.append("Good: clear and complete.")
        watch = [w for w in weak if w["prob"] < WEAK_WORD_PROB]
        if watch:
            parts.append(_work_on(watch[0], "Watch"))
        return " ".join(parts)

    parts.append("Close." if outcome == "PARTIAL" else "Not quite.")
    if accuracy < PARTIAL_ACCURACY and transcript:
        # Mostly other words: coaching single sounds would be noise. Say what was heard.
        parts.append(f"We heard “{transcript.strip()}”, which is not the sentence. Read it as written.")
        return " ".join(parts)
    if skipped:
        parts.append(f"You skipped {_list(skipped)}.")
    # The practised word first, then the weakest other word.
    focus = [w for w in target_words if w in weak] or weak
    if focus:
        parts.append(_work_on(focus[0], "Work on"))
    if len(parts) == 1:
        parts.append("Listen to the sentence and try it again next time.")
    return " ".join(parts)


def _work_on(word: dict, verb: str) -> str:
    if word["weak"]:
        return f"{verb} {_hint(word['weak'][0])} in “{word['text']}”."
    return f"{verb} “{word['text']}”."


def _list(items: list[str]) -> str:
    quoted = [f"“{i}”" for i in items[:3]]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + f" and {quoted[-1]}"


def attempt_row(analysis: dict, scored: ItemFeedback) -> dict:
    """Columns for speech_attempts: the measurements, without the audio."""
    speech, timing = scored.speech, analysis.get("timing") or {}
    phones = [{"word": w["text"], "ipa": p["ipa"], "prob": p["prob"]}
              for w in speech["words"] for p in w.get("phones") or []]
    return {
        "transcript": speech["transcript"],
        "pron_score": speech["score"],
        "accuracy": speech["accuracy"],
        "duration_ms": analysis.get("duration_ms"),
        "speech_ms": timing.get("speech_ms"),
        "onset_ms": timing.get("onset_ms"),
        "pause_count": timing.get("pause_count"),
        "longest_pause_ms": timing.get("longest_pause_ms"),
        "words_per_min": timing.get("words_per_min"),
        "words": [{k: w.get(k) for k in ("text", "prob", "score", "omitted")} for w in speech["words"]],
        "phones": phones,
    }

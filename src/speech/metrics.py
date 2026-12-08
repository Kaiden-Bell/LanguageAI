"""Speech timing from voice-activity segments. Pure functions: no models, easy to test.

Segments are (start, end) pairs in seconds, sorted, from Silero VAD. Times are measured on the whole
recording, so onset_ms is how long the learner took to start speaking after pressing Record.
"""

# A gap between speech segments at least this long counts as a pause a listener notices. Shorter
# gaps are ordinary breaths and word boundaries.
LONG_PAUSE_S = 0.7


def timing(segments: list[tuple[float, float]], n_words: int) -> dict:
    """{onset_ms, speech_ms, span_ms, pause_count, longest_pause_ms, words_per_min}. With no speech,
    every value is 0 except onset_ms, which is None."""
    if not segments:
        return {"onset_ms": None, "speech_ms": 0, "span_ms": 0, "pause_count": 0, "longest_pause_ms": 0,
                "words_per_min": 0.0}
    gaps = [b[0] - a[1] for a, b in zip(segments, segments[1:])]
    span = segments[-1][1] - segments[0][0]
    return {
        "onset_ms": round(segments[0][0] * 1000),
        "speech_ms": round(sum(end - start for start, end in segments) * 1000),
        "span_ms": round(span * 1000),
        "pause_count": sum(1 for g in gaps if g >= LONG_PAUSE_S),
        "longest_pause_ms": round(max(gaps, default=0.0) * 1000),
        # Over the span from first to last speech, so a slow start does not read as slow speech.
        "words_per_min": round(n_words / span * 60, 1) if span > 0 else 0.0,
    }


def trim_window(segments: list[tuple[float, float]], duration_s: float, pad_s: float = 0.3) -> tuple[float, float]:
    """The part of the recording worth scoring: first to last speech, padded. Silence before and after
    would otherwise read as "mostly silence" to the pronunciation scorer."""
    if not segments:
        return 0.0, duration_s
    return max(0.0, segments[0][0] - pad_s), min(duration_s, segments[-1][1] + pad_s)

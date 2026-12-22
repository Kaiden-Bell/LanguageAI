"""The speech models: Silero VAD (timing), faster-whisper (what was said) and pronunciada (how each
sound was said, against the text the learner was asked to read).

Everything runs on CPU. The models load once; one lock serialises inference, since the requests
compete for the same cores anyway.
"""

import io
import os
import threading

import numpy as np

import metrics

SAMPLE_RATE = 16000


class BadAudio(ValueError):
    """The upload could not be decoded, or is longer than allowed."""


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


class Engine:
    def __init__(self):
        from faster_whisper import WhisperModel
        from faster_whisper.vad import VadOptions
        from pronunciada import Scorer

        threads = _env_int("SPEECH_THREADS", 4)
        self.max_seconds = float(os.environ.get("SPEECH_MAX_SECONDS") or 20)
        self.whisper = WhisperModel(
            os.environ.get("WHISPER_MODEL") or "small",
            device="cpu",
            compute_type=os.environ.get("WHISPER_COMPUTE") or "int8",
            cpu_threads=threads,
            download_root=os.environ.get("WHISPER_CACHE") or None,
        )
        self.scorer = Scorer("es", threads=threads)
        # Split segments at 250 ms of silence so pauses are measurable; pad lightly so the gaps keep
        # close to their real length.
        self.vad_options = VadOptions(min_silence_duration_ms=250, speech_pad_ms=30, min_speech_duration_ms=100)
        self._lock = threading.Lock()

    def decode(self, audio: bytes) -> np.ndarray:
        from faster_whisper import decode_audio

        try:
            wav = decode_audio(io.BytesIO(audio), sampling_rate=SAMPLE_RATE)
        except Exception as exc:  # PyAV raises many types for a bad container
            raise BadAudio("The recording could not be read.") from exc
        if wav.size == 0:
            raise BadAudio("The recording is empty.")
        if wav.size / SAMPLE_RATE > self.max_seconds:
            raise BadAudio(f"The recording is longer than {self.max_seconds:g} seconds.")
        return wav

    def analyze(self, audio: bytes, text: str | None) -> dict:
        wav = self.decode(audio)
        with self._lock:
            return self._analyze(wav, text)

    def _analyze(self, wav: np.ndarray, text: str | None) -> dict:
        from faster_whisper.vad import get_speech_timestamps

        duration = wav.size / SAMPLE_RATE
        segments = [(s["start"] / SAMPLE_RATE, s["end"] / SAMPLE_RATE)
                    for s in get_speech_timestamps(wav, self.vad_options, sampling_rate=SAMPLE_RATE)]
        out = {"duration_ms": round(duration * 1000), "transcript": "", "words": [], "pronunciation": None,
               "segments": [[round(a, 3), round(b, 3)] for a, b in segments]}
        if not segments:
            out.update(no_speech=True, timing=metrics.timing([], 0))
            return out

        start, end = metrics.trim_window(segments, duration)
        clip = wav[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)]
        # No initial_prompt with the expected text: it would steer the transcript towards what the
        # learner should have said and hide what they did say.
        found, _ = self.whisper.transcribe(
            clip, language="es", beam_size=5, word_timestamps=True, vad_filter=False,
            condition_on_previous_text=False,
        )
        words = [{"text": w.word.strip(), "start": round(w.start + start, 3), "end": round(w.end + start, 3),
                  "prob": round(w.probability, 3)}
                 for seg in found for w in (seg.words or []) if w.word.strip()]
        out["words"] = words
        out["transcript"] = " ".join(w["text"] for w in words)
        out["timing"] = metrics.timing(segments, len(words))
        out["no_speech"] = not words
        if text and words:
            out["pronunciation"] = summarize(self.scorer.score(clip, text))
        return out


def summarize(result) -> dict:
    """The parts of a pronunciada SentenceResult the app uses. `prob` decides (pass/fail probability),
    `score` is the grade to show; pronunciada documents them that way."""
    audio = result.audio or {}
    return {
        "prob": round(result.prob, 3),
        "fluency": _r(result.fluency),
        "completeness": _r(result.completeness),
        "scores": {k: _r(v) for k, v in (result.scores or {}).items()},
        "issues": list(audio.get("issues") or []),
        "warnings": list(result.warnings or []),
        "words": [
            {
                "text": w.text,
                "prob": round(w.prob, 3),
                "score": _r(w.score),
                "omitted": bool(w.omitted),
                "phones": [{"ipa": _display_ipa(p.ipa), "prob": round(p.prob, 3), "score": _r(p.score)}
                           for p in w.phones],
            }
            for w in result.words
        ],
    }


# pronunciada scores Spanish in its phone model's labels, which write the tap as r and the trill as ɾ
# (pronunciada/text/es.py). Shown to a learner, standard IPA: the trill in "perro" is r, the tap in
# "pero" is ɾ. Scores are unaffected; only the label is swapped back.
_ES_DISPLAY = {"r": "ɾ", "ɾ": "r"}


def _display_ipa(ipa: str) -> str:
    return _ES_DISPLAY.get(ipa, ipa)


def _r(value):
    return None if value is None else round(float(value), 3)

import metrics


def test_no_speech():
    t = metrics.timing([], 0)
    assert t["onset_ms"] is None and t["speech_ms"] == 0 and t["words_per_min"] == 0.0


def test_timing_counts_only_long_pauses():
    # Speech 0.5-1.5, a 0.3 s gap (a breath), 1.8-2.6, a 0.9 s gap (a pause), 3.5-4.0.
    segments = [(0.5, 1.5), (1.8, 2.6), (3.5, 4.0)]
    t = metrics.timing(segments, n_words=7)
    assert t["onset_ms"] == 500
    assert t["speech_ms"] == 2300
    assert t["span_ms"] == 3500
    assert t["pause_count"] == 1
    assert t["longest_pause_ms"] == 900
    assert t["words_per_min"] == 120.0  # 7 words over 3.5 s


def test_trim_window_pads_and_clamps():
    assert metrics.trim_window([(0.1, 1.0), (1.5, 2.9)], 3.0) == (0.0, 3.0)
    assert metrics.trim_window([(1.0, 2.0)], 5.0) == (0.7, 2.3)
    assert metrics.trim_window([], 4.0) == (0.0, 4.0)

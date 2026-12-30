"""Preview bridge contracts and real MP4 boundary tests."""
from fractions import Fraction
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rough_cut_checks as checks
import rough_cut_preview as bridge
import stress_rough_cut_parity as parity

VIDEO = dict(codec_type="video", avg_frame_rate="30000/1001", r_frame_rate="30000/1001",
             start_pts=0, nb_frames="100")
AUDIO = dict(codec_type="audio", start_pts=0, sample_rate="48000")
SOURCE = dict(path="synthetic.mp4", sha256="a" * 64)
PLAN = dict(schema=bridge.SCHEMA, fps=30000 / 1001, sourceFrames=100, cutFrames=4,
            segments=[dict(id="a", start=0, end=3), dict(id="b", start=99, end=100)])


@pytest.mark.parametrize("numerator", [24000, 30000, 60000])
def test_ntsc_half_frame_and_both_neighbors(numerator):
    fps = numerator / 1001
    for k in range(100_000):
        tie = float(Fraction((2 * k + 1) * 1001, 2 * numerator))
        assert bridge.seconds_to_frame(math.nextafter(tie, 0), fps) == k
        assert bridge.seconds_to_frame(tie, fps) == k + 1
        assert bridge.seconds_to_frame(math.nextafter(tie, math.inf), fps) == k + 1


def test_json_clock_does_not_snap_non_ntsc_rates_or_early_times():
    assert bridge.seconds_to_frame(0.05005, 30000 / 1001) == 2
    assert bridge.seconds_to_frame(0.05005, 29.97) == 1
    assert bridge.seconds_to_frame(0.58, 25) == 15
    assert bridge.seconds_to_frame(math.nextafter(0.58, 0), 25) == 14
    assert bridge.seconds_to_frame(Fraction(1001, 20000), Fraction(30000, 1001)) == 2
    for invalid in (True, -1, None, math.inf, math.nan, 2**53):
        with pytest.raises(ValueError):
            bridge.seconds_to_frame(invalid, 25)


def test_exclusive_end_last_frame_and_exact_clock():
    args, timeline = bridge.compile_cut(PLAN, [VIDEO, AUDIO], SOURCE)
    graph = args[args.index("-filter_complex") + 1]
    assert "between(n,0,2)+between(n,99,99)" in graph
    assert "settb=expr=1001/30000,setpts=N" in graph
    assert args[args.index("-enc_time_base:v") + 1] == "1001/30000"
    assert "atrim=start_sample=158558:end_sample=160160" in graph
    first, last = checks.timeline_rows(timeline)
    assert first["target_end"] == last["target_start"] == 3003 / 30000
    assert last["source_end"] == 100100 / 30000
    assert last["target_end"] == 4004 / 30000
    silent, other = bridge.compile_cut(PLAN, [VIDEO], SOURCE)
    assert "-an" in silent and "atrim" not in silent[1]
    assert other == timeline


def test_track_clocks_are_independent_and_every_track_is_mapped_in_source_order():
    tracks = [dict(AUDIO, index=1, channels=2, channel_layout="stereo"),
              dict(AUDIO, index=3, sample_rate="44100", channels=1, channel_layout="mono")]
    args, _ = bridge.compile_cut(PLAN, [dict(VIDEO, index=0), *tracks], SOURCE)
    graph = args[1]
    assert "[0:a:0]atrim=start_sample=158558:end_sample=160160" in graph
    assert "[0:a:1]atrim=start_sample=145676:end_sample=147147" in graph
    assert [args[i + 1] for i, arg in enumerate(args) if arg == "-map"] == ["[v]", "[a0]", "[a1]"]
    assert args[args.index("-b:a:0") + 1] == "256k"
    assert args[args.index("-b:a:1") + 1] == "192k"
    assert graph.count("concat=n=2:v=0:a=1") == 2
    assert "asettb=1/48000,asetpts=N[a0]" in graph
    assert "asettb=1/44100,asetpts=N[a1]" in graph
    # The natural NTSC length of the final window is one sample longer
    # than its length in the packed 48 kHz clock.
    assert "end_sample=160160,atrim=end_sample=1601" in graph
    for bad, message in [
        (dict(start_pts=1), "aligned_audio"), (dict(start_pts=None), "aligned_audio"),
        (dict(sample_rate="N/A"), "clock_unavailable"), (dict(sample_rate=0), "aligned_audio"),
        (dict(index=1), "single_source_tracks"),
    ]:
        with pytest.raises(ValueError, match=message):
            bridge.compile_cut(PLAN, [VIDEO, tracks[0], dict(tracks[1], **bad)], SOURCE)


def test_half_sample_rounds_up_and_packed_audio_does_not_accumulate_join_error():
    assert bridge._sample_at(3, 44100, Fraction(24)) == 5513
    # Retain many one-frame windows that always round short on the source.
    rate = Fraction(60000, 1001)
    rows = [dict(start=5 * i + 2, end=5 * i + 3) for i in range(2000)]
    graph = list(bridge._audio_graph(0, 48000, rate, rows))
    assert len(graph) == 2001
    assert sum("apad=pad_len=1" in chain for chain in graph) == 1600
    assert all("atrim=end_sample=" not in chain for chain in graph)
    assert 2000 * 800 + 1600 == bridge._sample_at(2000, 48000, rate)


def test_output_stream_loss_remix_clock_drift_and_truncation_are_rejected():
    inputs = [VIDEO, dict(AUDIO, index=1, channels=2, channel_layout="stereo"),
              dict(AUDIO, index=2, channels=1, channel_layout="mono")]
    first, last = [dict(s, duration_ts=6406, time_base="1/48000") for s in inputs[1:]]
    bridge._verify_output_audio(inputs, [VIDEO, first, last], 4)
    for change in (dict(start_pts=1), dict(duration_ts=6405), dict(duration_ts=6407),
                   dict(time_base="0/0"), dict(sample_rate="44100"), dict(channels=2),
                   dict(channel_layout="stereo")):
        with pytest.raises(ValueError, match="candidate_audio"):
            bridge._verify_output_audio(inputs, [VIDEO, first, dict(last, **change)], 4)
    with pytest.raises(ValueError, match="candidate_audio_count"):
        bridge._verify_output_audio(inputs, [VIDEO, first], 4)


@pytest.mark.parametrize("change, reason", [
    (dict(schema="other"), "invalid_preview_export"),
    (dict(source_path="untrusted"), "invalid_preview_export"),
    (dict(sourceFrames=99), "source_clock_mismatch"),
    (dict(fps=29.97), "source_clock_mismatch"),
    (dict(segments=[]), "empty_cut"),
    (dict(cutFrames=3), "length_mismatch"),
    (dict(cutFrames=True), "length_mismatch"),
    (dict(fps=math.nextafter(30000 / 1001, 0)), "source_clock_mismatch"),
])
def test_unbound_or_stale_plan(change, reason):
    with pytest.raises(ValueError, match=reason):
        bridge.compile_cut(dict(PLAN, **change), [VIDEO], SOURCE)


@pytest.mark.parametrize("change", [
    dict(id="a"), dict(id=""), dict(start=2), dict(start=100), dict(end=101),
    dict(start=True), dict(start=99.0), dict(start="99"), dict(keep=False), dict(speed=2),
])
def test_invalid_window_never_becomes_a_filter(change):
    first, last = PLAN["segments"]
    with pytest.raises(ValueError, match="invalid_preview_(window|segment)"):
        bridge.compile_cut(dict(PLAN, segments=[first, dict(last, **change)]), [VIDEO], SOURCE)


@pytest.mark.parametrize("streams, reason", [
    ([], "single_source_tracks"),
    ([VIDEO, VIDEO], "single_source_tracks"),
    ([VIDEO, AUDIO, AUDIO], "single_source_tracks"),
    ([dict(VIDEO, avg_frame_rate="0/0")], "clock_unavailable"),
    ([dict(VIDEO, r_frame_rate="30/1")], "requires_cfr"),
    ([dict(VIDEO, nb_frames="N/A")], "clock_unavailable"),
    ([VIDEO, dict(AUDIO, start_pts=1)], "aligned_audio"),
])
def test_unusable_source_clock(streams, reason):
    with pytest.raises(ValueError, match=reason):
        bridge.compile_cut(PLAN, streams, SOURCE)


def test_replaced_edit_list_stops_before_render(tmp_path):
    media, plan = tmp_path / "source.mp4", tmp_path / "cut.json"
    media.write_bytes(b"synthetic")
    checks.write_new(plan, PLAN)
    original = checks.ref(plan)
    plan.write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="input_changed"):
        bridge.render_candidate(checks.ref(media), original, tmp_path / "candidate")
    assert not (tmp_path / "candidate").exists()


def test_judge_cannot_skip_truncated_missing_or_duplicated_frames():
    expected = [0, 1, 9, 15]
    assert parity.judge(expected, expected) == 0
    for empty in ([], expected[:-1], expected + [16]):
        with pytest.raises(AssertionError, match="empty or truncated"):
            parity.judge(expected, empty)
    with pytest.raises(AssertionError, match="empty or truncated"):
        parity.judge([], [])
    with pytest.raises(AssertionError, match="invalid frame"):
        parity.judge(expected, [0, True, 9, 15])
    for n, altered in enumerate(([1, 1, 9, 15], [0, 0, 9, 15], [0, 1, 11, 15], [0, 1, 9, 13])):
        with pytest.raises(parity.WrongFrame) as error:
            parity.judge(expected, altered)
        assert (error.value.index, error.value.delta) == (n, altered[n] - expected[n])
    with pytest.raises(ValueError, match="nonempty"):
        parity.scenarios(0, 0, 1)


def test_black_white_or_ambiguous_slate_is_not_evidence_of_a_shift():
    assert parity.read_slate([16] * 8 + [235] * 8) == 0
    for values in ([16] * 16, [235] * 16, [128] * 16, []):
        with pytest.raises(AssertionError, match="slate"):
            parity.read_slate(values)


@pytest.mark.parametrize("rate,audio", [(Fraction(25), False), (Fraction(30000, 1001), True)])
def test_long_gop_b_frame_singleton_keyframe_crossing_and_decoder_flush(tmp_path, rate, audio):
    from video_creation_pipeline import execution_receipts as outlet

    source, proof = parity.make_source(tmp_path, rate, audio, outlet, long_gop=True)
    structure = proof["structure"]
    assert structure["keyframes"] == [0, 120] and 97 in structure["b_frames"]
    assert structure["packet_pts_inversions"] > 0
    assert structure["flushed"][-1] == 159
    expected = [*range(96), 97, *range(99, 116), *range(118, 123), *range(154, 160)]

    def render(name, tick):
        windows = [(0, 96), (tick, tick + 1), (99, 116), (118, 123), (154, 160)]
        plan = dict(schema=bridge.SCHEMA, fps=float(rate), sourceFrames=160, cutFrames=len(expected),
                    segments=[dict(id=str(i), start=a, end=b) for i, (a, b) in enumerate(windows)])
        movie, _ = parity.render(tmp_path, name, plan, source, outlet)
        with outlet.ReviewResourceGuard() as guard:
            decoded = parity.decode(movie, rate, audio)
        parity.verify_guard(guard.receipt_metadata())
        return decoded

    assert parity.judge(expected, render("aligned", 97)) == 0
    for offset in (-1, 1):
        wrong = render(f"shift-{offset}", 97 + offset)
        assert wrong == expected[:96] + [97 + offset] + expected[97:]
        with pytest.raises(parity.WrongFrame) as error:
            parity.judge(expected, wrong)
        assert (error.value.index, error.value.delta) == (96, offset)

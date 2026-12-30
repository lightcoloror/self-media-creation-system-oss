"""Render true multi-stream candidates and deliberately misrouted controls."""
from fractions import Fraction
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rough_cut_audio as audio
import stress_rough_cut_parity as parity


M = ("mono", 48000)
S = ("stereo", 44100)
T = ("3.0", 48000)
F = ("5.0", 48000)
# Every group contains two streams with identical metadata. No codec, layout,
# sample-rate or track-count check can distinguish the swapped pair.
GROUPS = (
    ("24000/1001", (M, M)),
    ("30000/1001", (S, S)),
    ("60000/1001", (M, S, M)),
    ("24", (S, M, S)),
    ("25", (M, M, S)),
    ("30", (S, S, M)),
    ("50", (M, ("mono", 32000), M)),
    ("60", (S, ("stereo", 48000), S)),
    ("24000/1001", (M, S, S, M)),
    ("30000/1001", (S, M, M, S)),
    ("60000/1001", (T, S, T)),
    ("30000/1001", (F, M, F)),
)
WINDOWS = ((0, 5), (7, 15), (21, 22), (28, 37), (61, 66), (97, 98), (118, 123), (132, 135), (154, 160))
EXPECTED = [frame for a, b in WINDOWS for frame in range(a, b)]


def _inspect(movie, rate, specs, outlet):
    with outlet.ReviewResourceGuard() as guard:
        frames = parity.decode(movie, rate, specs, video_only=True)
        parity.judge(EXPECTED, frames)
        data = audio.read_tracks(movie, rate, frames, specs)
        rows = audio.measure(data, rate, frames, specs)
    parity.verify_guard(guard.receipt_metadata())
    return rows


def _control(root, name, args, source, rate, specs, outlet):
    movie = root / (name + ".mp4")
    receipt = root / (name + ".receipt.json")
    media = parity.checks.bound(source)
    outlet.execute_ffmpeg_with_receipt(
        "render", ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-i", str(media), *args, str(movie)],
        [{"role": "source", "path": media}], [{"role": "candidate", "path": movie}],
        receipt, guard_resource=True, timeout_s=120,
    )
    proof = parity.verify_receipt(outlet, receipt, movie)
    return _inspect(movie, rate, specs, outlet), proof


def _assert_routing(rows, specs, route):
    # Check every injected channel, including the ones the swap must leave alone.
    for track, channel, _, tone, lag in rows:
        assert abs(tone - audio.frequency(*route(track, channel))) <= 20
        assert abs(lag) <= 1
    with pytest.raises(audio.WrongSound) as fail:
        audio.judge(rows, EXPECTED, specs)
    assert fail.value.args[:3] == next((t, c, n) for t, c, n, _, _ in rows if (t, c) != route(t, c))


def _channel_summary(rows, specs):
    channels = []
    for t, (layout, _) in enumerate(specs):
        for c, speaker in enumerate(audio.CHANNELS[layout]):
            readings = [(tone, abs(lag)) for i, j, _, tone, lag in rows if (i, j) == (t, c)]
            tones, offsets = zip(*readings, strict=True)
            channels.append(dict(track=t, channel=c, speaker=speaker, expected_hz=audio.frequency(t, c),
                                 min_hz=min(tones), max_hz=max(tones), max_lag=max(offsets)))
    return channels


def test_silence_missing_or_duplicate_channels_do_not_count_as_evidence():
    import numpy as np

    with pytest.raises(AssertionError, match="missing pulse"):
        audio.measure([np.zeros((1, 1920))], Fraction(25), [0], (M,))
    first = (0, 0, 0, 300, 0)
    for bad in ([], [first], [first, first], [first, (1, 0, 1, 1300, 0)]):
        with pytest.raises(AssertionError, match="incomplete"):
            audio.judge(bad, [0], (M, M))


@pytest.mark.parametrize("group", range(len(GROUPS)), ids=[f"mix-{i + 1:02}" for i in range(len(GROUPS))])
def test_multitrack_atrim_and_real_faults(tmp_path, group):
    from video_creation_pipeline import execution_receipts as outlet

    clock, specs = GROUPS[group]
    rate = Fraction(clock)
    source, original = parity.make_source(tmp_path, rate, specs, outlet, long_gop=True)
    plan = dict(schema=parity.preview.SCHEMA, fps=float(rate), sourceFrames=parity.FRAMES,
                cutFrames=len(EXPECTED), segments=[dict(id=str(i), start=a, end=b)
                                                  for i, (a, b) in enumerate(WINDOWS)])
    movie, clean = parity.render(tmp_path, "clean", plan, source, outlet)
    positive = _inspect(movie, rate, specs, outlet)
    maximum = audio.judge(positive, EXPECTED, specs)
    assert maximum == 0, "fixture pulse moved off its exact source-to-target sample"
    proofs = {"source": original["mp4"], "candidate": clean["mp4"]}
    streams = outlet.probe_media_metadata(source["path"])["streams"]
    args, _ = parity.preview.compile_cut(plan, streams, source)
    a, b = next((a, b) for a in range(len(specs)) for b in range(a + 1, len(specs)) if specs[a] == specs[b])
    swapped = args.copy()
    x, y = (swapped.index(f"[a{n}]") for n in (a, b))
    swapped[x], swapped[y] = swapped[y], swapped[x]
    wrong, proof = _control(tmp_path, "swapped", swapped, source, rate, specs, outlet)
    _assert_routing(wrong, specs, lambda t, c: ({a: b, b: a}.get(t, t), c))
    proofs["swapped"] = proof["mp4"]

    # Move only the audio slice of one interior window. Preserve duration,
    # video, codec, stream order, and the other tracks in the actual encode.
    track = group % len(specs)
    hz = specs[track][1]
    delta = (1 if group % 2 else -1) * (hz // 400)
    left, right = (audio.sample(n / rate, hz) for n in WINDOWS[3])
    shifted = args.copy()
    before = f"[0:a:{track}]atrim=start_sample={left}:end_sample={right}"
    after = f"[0:a:{track}]atrim=start_sample={left + delta}:end_sample={right + delta}"
    assert shifted[1].count(before) == 1
    shifted[1] = shifted[1].replace(before, after)
    moved, proof = _control(tmp_path, "shifted", shifted, source, rate, specs, outlet)
    proofs["shifted"] = proof["mp4"]
    for t, c, n, tone, lag in moved:
        assert abs(tone - audio.frequency(t, c)) <= 20
        expected_lag = -delta if t == track and WINDOWS[3][0] <= EXPECTED[n] < WINDOWS[3][1] else 0
        assert abs(lag - expected_lag) <= 1
    with pytest.raises(audio.WrongTiming) as fail:
        audio.judge(moved, EXPECTED, specs)
    assert fail.value.args[:3] == (track, 0, EXPECTED.index(WINDOWS[3][0]))

    if any(layout == "stereo" for layout, _ in specs):
        target = next(i for i, (layout, _) in enumerate(specs) if layout == "stereo")
        reversed_lr = args.copy()
        label = f"[a{target}]"
        assert reversed_lr[1].count(label) == 1
        reversed_lr[1] = reversed_lr[1].replace(label, ",pan=stereo|c0=c1|c1=c0" + label)
        flipped, proof = _control(tmp_path, "reversed", reversed_lr, source, rate, specs, outlet)
        _assert_routing(flipped, specs, lambda t, c: (t, 1 - c if t == target else c))
        proofs["reversed"] = proof["mp4"]
    assert len(set(proofs.values())) == len(proofs)
    result = dict(group=group + 1, rate=clock, specs=specs, frames=len(EXPECTED), checks=len(positive),
                  max_lag=maximum, swap=[a, b], shifted_track=track, shifted_samples=delta,
                  hashes=proofs, channels=_channel_summary(positive, specs))
    print("AUDIO_RESULT", json.dumps(result))

"""Offline integration test. Every edit and its negative control get their own MP4."""
import argparse
from collections import Counter
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import rough_cut_checks as checks
import rough_cut_preview as preview
import rough_cut_audio as markers

HERE = Path(__file__).resolve().parent
RATES = tuple(map(Fraction, ("24", "25", "30", "50", "60", "24000/1001", "30000/1001", "60000/1001")))
FRAMES = 160
LONG_GOP = 120


class WrongFrame(AssertionError):
    def __init__(self, index, expected, decoded):
        self.index = index
        self.delta = decoded - expected
        super().__init__(f"cut[{index}] expected source {expected}, decoded {decoded} (delta {self.delta:+d})")


def judge(expected, decoded):
    """Exact identity is required even for the one-frame inserts at a join."""
    if not expected or len(decoded) != len(expected):
        raise AssertionError(f"empty or truncated/extended cut: {len(expected)} vs {len(decoded)}")
    maximum = 0
    for n, (want, got) in enumerate(zip(expected, decoded, strict=True)):
        if any(type(x) is not int or not 0 <= x < FRAMES for x in (want, got)):
            raise AssertionError("missing or invalid frame identity")
        maximum = max(maximum, abs(got - want))
        if got != want:
            raise WrongFrame(n, want, got)
    return maximum


def read_slate(luma):
    # Eight binary bars and their inverse. Reject corrupt or ambiguous pixels,
    # including a decoder returning only black or only white.
    if len(luma) != 16 or any(64 < y < 192 for y in luma):
        raise AssertionError("unreadable frame slate")
    code = sum((value >= 192) << bit for bit, value in enumerate(luma))
    if (code >> 8) ^ (code & 255) != 255:
        raise AssertionError("frame slate complement mismatch")
    return code & 255


def decode(movie, rate, audio, *, video_only=False):
    import av

    result = []
    with av.open(str(movie)) as container:
        specs = markers.tracks(audio)
        if len(container.streams.video) != 1 or len(container.streams.audio) != len(specs):
            raise AssertionError("unexpected output tracks")
        stream = container.streams.video[0]
        stream.thread_count = 1
        if stream.codec_context.name != "h264" or stream.average_rate != rate:
            raise AssertionError(f"output clock or codec changed: {stream.average_rate} vs {rate}")
        for n, frame in enumerate(container.decode(stream)):
            if frame.pts is None or frame.pts * frame.time_base != n / rate:
                raise AssertionError(f"non-contiguous presentation timestamp at frame {n}")
            if (frame.width, frame.height, frame.format.name) != (128, 32, "yuv420p"):
                raise AssertionError("unexpected frame format")
            plane = frame.planes[0]
            start = plane.line_size * 16
            result.append(read_slate(bytes(plane)[start + 4:start + 128:8]))
    if specs and not video_only:
        data = markers.read_tracks(movie, rate, result, specs)
        markers.judge(markers.measure(data, rate, result, specs), result, specs)
    return result


def verify_guard(guard):
    lock = guard["lock"]
    if guard["decision"] != "admitted" or not lock["acquired"] or not lock["released"] or lock["slots"] != 1:
        raise AssertionError("missing single-slot admission or release")


def verify_receipt(outlet, path, movie):
    receipt = checks.load(path)
    outlet.validate_ffmpeg_execution_receipt(receipt)
    verify_guard(receipt["resource_guard"])
    artifact = checks.ref(movie)
    outputs = receipt["outputs"]
    if (receipt["operation"] != "render" or receipt["command"][-1] != str(movie)
            or len(outputs) != 1 or any(outputs[0]["artifact"][k] != v for k, v in artifact.items())):
        raise AssertionError("unbound render")
    return {"mp4": artifact["sha256"], "receipt": receipt["receipt_sha256"]}


def inspect_long_gop(movie, rate):
    """Check actual packet reordering and decoded picture types, not encoder options."""
    import av

    keys, b_frames, packets, display, flushed = [], [], [], [], []
    with av.open(str(movie)) as container:
        stream = container.streams.video[0]
        stream.thread_count = 1
        if "mp4" not in container.format.name.split(",") or stream.codec_context.name != "h264":
            raise AssertionError("expected H.264 in MP4")
        for packet in container.demux(stream):
            if packet.size:
                if packet.dts is None or packet.pts is None:
                    raise AssertionError("missing packet clock")
                packets.append((packet.dts, packet.pts))
            # The final flush packet can still produce delayed pictures.
            for frame in packet.decode():
                index = len(display)
                if not packet.size:
                    flushed.append(index)
                if frame.pts is None or frame.pts * frame.time_base != index / rate:
                    raise AssertionError("unexpected display clock")
                display.append(frame.pts)
                if frame.key_frame:
                    keys.append(index)
                if frame.pict_type == av.video.frame.PictureType.B:
                    b_frames.append(index)
    inversions = sum(a[1] > b[1] for a, b in zip(packets, packets[1:]))
    if (len(display) != FRAMES or sorted(pts for _, pts in packets) != display
            or any(a[0] >= b[0] for a, b in zip(packets, packets[1:]))
            or keys != [0, LONG_GOP] or not inversions or 97 not in b_frames or FRAMES - 1 not in flushed
            or not any(i < LONG_GOP for i in b_frames) or not any(i > LONG_GOP for i in b_frames)):
        raise AssertionError("long GOP and B-frame reordering not exercised")
    return dict(keyframes=keys, b_frames=b_frames, packet_pts_inversions=inversions, flushed=flushed,
                frames=len(display), gop=LONG_GOP)


def make_source(root, rate, audio, outlet, *, long_gop=False):
    raw, movie, receipt = root / "slates.gray", root / "source.mp4", root / "encode.json"
    with raw.open("xb") as f:
        for frame in range(FRAMES):
            code = frame | ((frame ^ 255) << 8)
            row = b"".join(bytes([255 if code & (1 << i) else 0]) * 8 for i in range(16))
            if long_gop:
                # Motion outside the slate, with a stable stripe for the two independent decoders.
                band = bytes(32 + (x + frame * 2) % 180 for x in range(128))
                f.write(band * 12 + row * 8 + band[::-1] * 12)
            else:
                f.write(row * 32)
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-f", "rawvideo",
            "-pixel_format", "gray", "-video_size", "128x32", "-framerate", str(rate), "-i", str(raw)]
    inputs = [{"role": "slates", "path": raw}]
    markers.write_tracks(root, rate, FRAMES, markers.tracks(audio), args, inputs)
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-threads", "1"]
    if long_gop:
        args += ["-g", str(LONG_GOP), "-bf", "3", "-x264-params", "b-adapt=0:open-gop=0"]
    else:
        args += ["-g", "48", "-bf", "2"]
    args += ["-sc_threshold", "0", "-video_track_timescale", str(rate.numerator), str(movie)]
    outlet.execute_ffmpeg_with_receipt(
        "render", args, inputs, [{"role": "source", "path": movie}],
        receipt, guard_resource=True, timeout_s=60,
    )
    proof = verify_receipt(outlet, receipt, movie)
    with outlet.ReviewResourceGuard() as guard:
        judge(list(range(FRAMES)), decode(movie, rate, audio))
        if long_gop:
            proof["structure"] = inspect_long_gop(movie, rate)
    verify_guard(guard.receipt_metadata())
    return checks.ref(movie), proof


def scenarios(first, count, seed):
    if count <= 0 or first < 0:
        raise ValueError("a nonempty case range is required")
    specs = []
    for i in range(first, first + count):
        rate = RATES[i % len(RATES)]
        specs.append(dict(id=i, seed=seed, numerator=rate.numerator, denominator=rate.denominator, frames=FRAMES))
    response = subprocess.check_output(
        [os.environ.get("VIDEO_DELIVERY_TEST_NODE", "node"), str(HERE / "rough_cut_parity.cjs")],
        input=json.dumps(specs).encode(), timeout=90,
    )
    cases = json.loads(response)
    if ([c["id"] for c in cases] != list(range(first, first + count))
            or len({tuple(c["preview"]) for c in cases}) != count):
        raise AssertionError("missing or repeated edit cases")
    return cases


def render(root, name, plan, source, outlet):
    path = root / (name + ".json")
    checks.write_new(path, plan)
    movie, mapping, receipt = preview.render_candidate(source, checks.ref(path), root / name)
    proof = verify_receipt(outlet, receipt, movie)
    rows = checks.timeline_rows(checks.load(mapping))
    if len(rows) != len(plan["segments"]) or any(row["source_ref"] != source for row in rows):
        raise AssertionError("source map changed")
    cursor = 0
    for row, edit in zip(rows, plan["segments"], strict=True):
        stop = cursor + edit["end"] - edit["start"]
        keys = ("source_start", "source_end", "target_start", "target_end")
        if [preview.seconds_to_frame(row[k], plan["fps"]) for k in keys] != [edit["start"], edit["end"], cursor, stop]:
            raise AssertionError("source or output time changed in the candidate map")
        cursor = stop
    return movie, proof


def run_pair(root, case, source, outlet, rate, audio, expose_fault):
    began = time.monotonic()
    plan, expected = case["plan"], case["preview"]
    clean, positive = render(root, "clean", plan, source, outlet)
    # Move one retained one-frame window in the *render input*, leaving every
    # other pixel, the edit count, output duration and preview oracle alone.
    ranges = [dict(row) for row in plan["segments"]]
    pivot = ranges[case["injected"]]
    shift = 2 if (case["id"] // len(RATES) + case["id"]) % 2 else -2
    at = expected.index(pivot["start"])
    if pivot["end"] != pivot["start"] + 1:
        raise AssertionError("fault must change exactly one frame")
    pivot["start"] += shift
    pivot["end"] += shift
    faulty, negative = render(root, "shifted", dict(plan, segments=ranges), source, outlet)
    with outlet.ReviewResourceGuard() as guard:
        decoded = decode(clean, rate, audio)
        wrong = decode(faulty, rate, audio)
    verify_guard(guard.receipt_metadata())
    maximum = judge(expected, decoded)
    if positive["mp4"] == negative["mp4"]:
        raise AssertionError("negative control reused the positive output")
    if wrong != decoded[:at] + [expected[at] + shift] + decoded[at + 1:]:
        raise AssertionError("control did not decode to exactly the requested mutation")
    try:
        judge(expected, wrong)
    except WrongFrame as error:
        if expose_fault or (error.index, error.delta) != (at, shift):
            raise
    else:
        raise AssertionError("judge accepted a real shifted MP4")
    return dict(case, decoded=decoded, wrong=wrong, rate=str(rate), audio=audio, max_error=maximum,
                rejected_at=at, shift=shift, positive=positive, negative=negative,
                seconds=round(time.monotonic() - began, 5))


def run(output, first=0, count=1000, seed=20261229, expose_fault=False, long_gop=False):
    from video_creation_pipeline import execution_receipts as outlet

    output = Path(output).resolve()
    output.mkdir()
    cases = scenarios(first, count, seed)
    totals = Counter()
    worst = 0
    started = time.monotonic()
    with (output / "cases.jsonl").open("x", encoding="utf8") as log:
        for i, rate in enumerate(RATES):
            batch = [c for c in cases if c["id"] % len(RATES) == i]
            if not batch:
                continue
            audio = rate != 50
            with tempfile.TemporaryDirectory(dir=output) as group:
                source, proof = make_source(Path(group), rate, audio, outlet, long_gop=long_gop)
                for case in batch:
                    with tempfile.TemporaryDirectory(dir=group) as pair:
                        row = run_pair(Path(pair), case, source, outlet, rate, audio, expose_fault)
                    row.update(source=proof, seed=seed)
                    log.write(json.dumps(row, separators=(",", ":")) + "\n")
                    log.flush()
                    totals.update(cases=1, frames=len(row["decoded"]), rejected=1,
                                  state_checks=row["checked"], state_positions=row["positions"])
                    worst = max(worst, row["max_error"])
                    if totals["cases"] % 10 == 0 or totals["cases"] == 1:
                        print(rate, dict(totals), "max_error", worst, flush=True)
    if totals["cases"] != count or totals["rejected"] != count or totals["frames"] < count or worst != 0:
        raise AssertionError("incomplete parity run")
    result = dict(totals, first=first, seed=seed, max_error=worst, seconds=round(time.monotonic() - started, 3))
    if long_gop:
        result["gop"] = LONG_GOP
    checks.write_new(output / "summary.json", result)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for JSON evidence only")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--long-gop", action="store_true", help="use the same B-frame source as the browser test")
    parser.add_argument("--expose-fault", action="store_true", help="fail on the first shifted MP4")
    run(**vars(parser.parse_args()))

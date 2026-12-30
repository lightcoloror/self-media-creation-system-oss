"""Compile a local, single-source CFR preview into a review candidate.

Only the caller supplies hash-bound files. The edit list contains source frame
numbers, never paths, FFmpeg options or an authorization to publish.
"""
from fractions import Fraction
import math
from pathlib import Path

import rough_cut_checks as checks


SCHEMA = "self-media.rough-cut-preview.v1"
_NTSC = {n / 1001: Fraction(n, 1001) for n in (24000, 30000, 60000)}


def seconds_to_frame(seconds, fps):
    """Round a JSON time half up, including the nearest float of a rational tie."""
    if (type(fps) not in (int, float, Fraction) or not 1 <= fps <= 120
            or type(seconds) not in (int, float, Fraction) or not 0 <= seconds < 2**53):
        raise ValueError("invalid_preview_clock")
    rate = _NTSC.get(fps) or Fraction(str(fps))
    # A binary64 input represents an interval, ending halfway to the next
    # float. Exactly on that edge IEEE ties-to-even selects the even one.
    edge = Fraction(seconds)
    exclude = 0
    if isinstance(seconds, float):
        step = Fraction(math.ulp(seconds))
        exclude = int(edge / step) & 1
        edge += step / 2
    position = edge * rate
    n, d = position.as_integer_ratio()
    tick = (2 * n + d - exclude) // (2 * d)
    if tick >= 2**53:
        raise ValueError("preview_frame_out_of_range")
    return tick


def _source_clock(streams):
    videos = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    if len(videos) != 1:
        raise ValueError("preview_requires_single_source_tracks")
    video = videos[0]
    # Relative FFmpeg selectors 0:a:N follow demux order, not the global
    # stream index (which can include a video or subtitles in between).
    if len(audio) > 1:
        indices = [s.get("index") for s in audio]
        if (any(type(i) is not int or i < 0 for i in indices)
                or indices != sorted(set(indices)) or video.get("index") in indices):
            raise ValueError("preview_requires_single_source_tracks")
    try:
        rate = Fraction(video["avg_frame_rate"])
        nominal = Fraction(video["r_frame_rate"])
        count = int(video["nb_frames"])
        clocks = [(int(s["sample_rate"]), s.get("channels", 1)) for s in audio]
    except (KeyError, ValueError, TypeError, ZeroDivisionError) as exc:
        raise ValueError("preview_source_clock_unavailable") from exc
    if not 1 <= rate <= 120 or rate != nominal or count < 1:
        raise ValueError("preview_requires_cfr")
    if audio and (video.get("start_pts") != 0 or any(
            hz <= 0 or str(hz) != str(s["sample_rate"]) or s.get("start_pts") != 0
            or type(channels) is not int or channels <= 0
            for (hz, channels), s in zip(clocks, audio, strict=True))):
        raise ValueError("preview_requires_aligned_audio")
    return rate, count, clocks


def _sample_at(frame, hz, rate):
    return (2 * frame * hz * rate.denominator + rate.numerator) // (2 * rate.numerator)


def _audio_graph(track, hz, rate, segments):
    """Trim on the source clock, then fit each join to the packed clock."""
    labels = []
    cursor = 0
    for i, segment in enumerate(segments):
        start, end = segment["start"], segment["end"]
        left, right = _sample_at(start, hz, rate), _sample_at(end, hz, rate)
        stop = cursor + end - start
        length = _sample_at(stop, hz, rate) - _sample_at(cursor, hz, rate)
        if length <= 0 or right <= left:
            raise ValueError("preview_empty_audio_window")
        # Two equally long spans can round to lengths one sample apart.
        # Never borrow from a discarded frame, or let that error accumulate.
        trim = f"[0:a:{track}]atrim=start_sample={left}:end_sample={right}"
        if length < right - left:
            trim += f",atrim=end_sample={length}"
        elif length > right - left:
            trim += ",apad=pad_len=1"
        labels.append(f"[a{track}_{i}]")
        yield f"{trim},asetpts=PTS-STARTPTS{labels[-1]}"
        cursor = stop
    yield f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1,asettb=1/{hz},asetpts=N[a{track}]"


def compile_cut(plan, streams, source):
    """Return the filter graph and a timeline_rows-compatible map for that graph."""
    rate, frames, clocks = _source_clock(streams)
    if (not isinstance(plan, dict) or plan.get("schema") != SCHEMA
            or set(plan) != {"schema", "fps", "sourceFrames", "cutFrames", "segments"}):
        raise ValueError("invalid_preview_export")
    if (type(plan["fps"]) not in (int, float) or not 1 <= plan["fps"] <= 120
            or plan["fps"] != float(rate)
            or type(plan["sourceFrames"]) is not int or plan["sourceFrames"] != frames):
        raise ValueError("preview_source_clock_mismatch")
    if not isinstance(plan["segments"], list) or not plan["segments"]:
        raise ValueError("preview_empty_cut")
    ids, windows, rows = set(), [], []
    cursor = last = 0
    for row in plan["segments"]:
        if not isinstance(row, dict) or set(row) != {"id", "start", "end"}:
            raise ValueError("invalid_preview_segment")
        name, start, end = row["id"], row["start"], row["end"]
        if (not isinstance(name, str) or not name or name.strip() != name or name in ids
                or any(c in name for c in "\r\n\t")
                or type(start) is not int or type(end) is not int or not last <= start < end <= frames):
            raise ValueError("invalid_preview_window")
        ids.add(name)
        last = end
        # select's between is inclusive. Rebuild PTS on the exact input clock
        # after dropping frames, independently of AAC padding or concat duration.
        windows.append(f"between(n,{start},{end - 1})")
        stop = cursor + (end - start)
        rows.append(dict(id=name, source_ref=source, source_start=float(start / rate),
                         source_end=float(end / rate), target_start=float(cursor / rate),
                         target_end=float(stop / rate)))
        cursor = stop
    if type(plan["cutFrames"]) is not int or cursor != plan["cutFrames"]:
        raise ValueError("preview_cut_length_mismatch")
    clock = f"{rate.denominator}/{rate.numerator}"
    graph = [f"[0:v:0]select='{'+'.join(windows)}',settb=expr={clock},setpts=N[v]"]
    for track, (hz, _) in enumerate(clocks):
        graph.extend(_audio_graph(track, hz, rate, plan["segments"]))
    timeline = dict(fps=float(rate), sourceFrames=frames, cutFrames=cursor, segments=rows)
    checks.timeline_rows(timeline)
    args = ["-filter_complex", ";".join(graph), "-map", "[v]", "-fps_mode:v", "passthrough",
            "-enc_time_base:v", clock, "-video_track_timescale", str(rate.numerator),
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p"]
    if clocks:
        for track, (_, channels) in enumerate(clocks):
            # Budget per stream. A flat 192k ceiling distorts short
            # transients on the stereo, 3.0 and 5.0 marker fixtures.
            kbps = max(192, 128 * channels)
            args.extend(["-map", f"[a{track}]", f"-b:a:{track}", f"{kbps}k"])
        args.extend(["-c:a", "aac", "-movie_timescale", "1000000"])
    else:
        args.append("-an")
    return args, timeline


def _verify_output_audio(streams, encoded, cut_frames):
    """Reject silent stream loss, remixes and truncation before returning a candidate."""
    rate, _, clocks = _source_clock(streams)
    inputs = [s for s in streams if s["codec_type"] == "audio"]
    outputs = [s for s in encoded if s["codec_type"] == "audio"]
    if len(outputs) != len(inputs):
        raise ValueError("preview_candidate_audio_count")
    for (hz, channels), original, result in zip(clocks, inputs, outputs, strict=True):
        try:
            duration = int(result["duration_ts"]) * Fraction(result["time_base"]) * hz
        except (KeyError, ValueError, TypeError, ZeroDivisionError) as exc:
            raise ValueError("preview_candidate_audio_clock") from exc
        if (result.get("start_pts") != 0 or result.get("sample_rate") != str(hz)
                or result.get("channels") != channels
                or (original.get("channel_layout") and result.get("channel_layout") != original["channel_layout"])
                or duration != _sample_at(cut_frames, hz, rate)):
            raise ValueError("preview_candidate_audio_mismatch")


def render_candidate(source, edit_list, directory):
    """Render a local preview candidate and write its timeline and render receipt."""
    from video_creation_pipeline import execution_receipts as outlet

    media, plan = checks.bound(source), checks.bound(edit_list)
    streams = outlet.probe_media_metadata(media)["streams"]
    args, timeline = compile_cut(checks.load(plan), streams, source)
    directory = Path(directory)
    directory.mkdir()
    movie = directory / "preview-candidate.mp4"
    mapping = directory / "source-timeline-map.json"
    receipt = directory / "render-receipt.json"
    checks.write_new(mapping, timeline)
    outlet.execute_ffmpeg_with_receipt(
        "render", ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-i", str(media), *args, str(movie)],
        [{"role": "source", "path": media}, {"role": "preview_edit_list", "path": plan},
         {"role": "timeline", "path": mapping}],
        [{"role": "candidate", "path": movie}], receipt, guard_resource=True, timeout_s=3600,
    )
    checks.bound(source)
    checks.bound(edit_list)
    _verify_output_audio(streams, outlet.probe_media_metadata(movie)["streams"], timeline["cutFrames"])
    return movie, mapping, receipt

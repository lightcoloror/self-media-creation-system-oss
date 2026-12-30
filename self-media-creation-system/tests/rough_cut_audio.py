"""Independent, audible sample clock for the synthetic rough-cut MP4s."""
from fractions import Fraction


DEFAULT = (("mono", 48000),)
CHANNELS = {"mono": ("FC",), "stereo": ("FL", "FR"), "3.0": ("FL", "FR", "FC"),
            "5.0": ("FL", "FR", "FC", "BL", "BR")}


class WrongSound(AssertionError):
    """A decoded channel carries another channel's tone."""


class WrongTiming(AssertionError):
    """An otherwise recognizable pulse is not at its video frame's time."""


def tracks(audio):
    return DEFAULT if audio is True else (() if audio is False else audio)


def sample(time, hz):
    return int(time * hz + Fraction(1, 2))


def frequency(track, channel):
    return 300 + track * 1000 + channel * 180


def _phase(frame):
    # 160 different fractional offsets, with room for a search on both sides.
    return Fraction(419 + (frame * 61) % 163, 1000)


def _pulse(hz):
    import numpy as np

    radius = hz // 600
    t = np.arange(-radius, radius + 1) / hz
    # A short swept pulse has one sharp correlation peak even after AAC.
    return np.hanning(len(t)) * np.cos(2 * np.pi * (5500 * t + 600000 * t * t))


def write_tracks(root, rate, frames, specs, args, inputs):
    """Add finite interleaved PCM inputs, one frequency per track/channel."""
    import numpy as np

    for i, (layout, hz) in enumerate(specs):
        path = root / f"track-{i}.f32"
        samples = sample(frames / rate, hz)
        axis = np.arange(samples) / hz
        channels = len(CHANNELS[layout])
        pcm = np.stack([0.23 * np.sin(2 * np.pi * frequency(i, c) * axis) for c in range(channels)], axis=1)
        pulse = _pulse(hz)
        for frame in range(frames):
            left = sample((frame + _phase(frame)) / rate, hz) - len(pulse) // 2
            pcm[left:left + len(pulse)] += 0.64 * pulse[:, None]
        with path.open("xb") as output:
            output.write(pcm.astype("<f4").tobytes())
        inputs.append({"role": f"markers_{i}", "path": path})
        args.extend(["-f", "f32le", "-ar", str(hz), "-ch_layout", layout, "-i", str(path)])
    args.extend(["-map", "0:v:0"])
    for i, (layout, _) in enumerate(specs):
        channels = len(CHANNELS[layout])
        budget = max(192, 128 * channels)
        args.extend(["-map", f"{i + 1}:a:0", f"-b:a:{i}", f"{budget}k"])
    if specs:
        args.extend(["-c:a", "aac", "-movie_timescale", "1000000"])


def read_tracks(movie, rate, frames, specs):
    """Demux and decode every AAC stream, checking its own presentation clock."""
    import av
    import numpy as np

    pcm = []
    with av.open(str(movie)) as container:
        streams = container.streams.audio
        if len(streams) != len(specs) or not frames:
            raise AssertionError("missing or extra audio stream / empty video")
        chunks = [[] for _ in streams]
        counts = [0] * len(streams)
        indices = {stream.index: i for i, stream in enumerate(streams)}
        for stream, (layout, hz) in zip(streams, specs, strict=True):
            stream.thread_count = 1
            if (stream.codec_context.name != "aac" or stream.start_time != 0 or stream.rate != hz
                    or tuple(c.name for c in stream.layout.channels) != CHANNELS[layout]):
                raise AssertionError("wrong codec, origin, sample rate or speaker order")
            if stream.duration is None or stream.duration * stream.time_base * hz != sample(len(frames) / rate, hz):
                raise AssertionError(f"audio duration differs from packed video on stream {stream.index}")
        for packet in container.demux(*streams):
            i = indices[packet.stream.index]
            layout, hz = specs[i]
            for frame in packet.decode():
                if frame.pts is None or frame.pts * frame.time_base * hz != counts[i]:
                    raise AssertionError(f"audio PTS gap on track {i} at {counts[i]}")
                data = frame.to_ndarray()
                if data.shape != (len(CHANNELS[layout]), frame.samples) or not np.isfinite(data).all():
                    raise AssertionError("invalid decoded audio")
                chunks[i].append(data)
                counts[i] += frame.samples
        for i, (_, hz) in enumerate(specs):
            length = sample(len(frames) / rate, hz)
            # A decoder can return the rest of the final AAC access unit.
            if not length <= counts[i] < length + 1024:
                raise AssertionError(f"missing samples or excess AAC tail on track {i}")
            pcm.append(np.concatenate(chunks[i], axis=1)[:, :length])
    return pcm


def measure(pcm, rate, frames, specs):
    """Read tones and pulse offsets for every channel of every displayed slate."""
    import numpy as np

    rows = []
    for track, (data, (layout, hz)) in enumerate(zip(pcm, specs, strict=True)):
        pulse = _pulse(hz)
        radius, search = len(pulse) // 2, hz // 250
        for channel, wave in enumerate(data):
            for i, source in enumerate(frames):
                if not i or source != frames[i - 1] + 1:
                    # Derive joins from the video pixels, not from the filter graph.
                    origin = sample(i / rate, hz) - sample(source / rate, hz)
                center = origin + sample((source + _phase(source)) / rate, hz)
                region = wave[center - radius - search:center + radius + search + 1]
                scores = np.correlate(region, pulse, "valid")
                if len(scores) != 2 * search + 1 or scores.max() < 0.18 * (pulse @ pulse):
                    raise AssertionError(f"missing pulse on track {track}, channel {channel}, frame {i}")
                lag = int(scores.argmax()) - search
                chunk = wave[sample(i / rate, hz):sample((i + 1) / rate, hz)]
                spectrum = np.abs(np.fft.rfft(chunk, n=hz // 10))
                if spectrum.max() < 0.05 * len(chunk):
                    raise AssertionError("missing channel tone")
                tone = int(spectrum.argmax()) * 10
                rows.append((track, channel, i, tone, lag))
    return rows


def judge(rows, frames, specs):
    required = [(t, c, i) for t, (layout, _) in enumerate(specs)
                for c in range(len(CHANNELS[layout])) for i in range(len(frames))]
    if not rows or [row[:3] for row in rows] != required:
        raise AssertionError("incomplete audio evidence")
    for track, channel, i, tone, lag in rows:
        if abs(tone - frequency(track, channel)) > 20:
            raise WrongSound(track, channel, i, tone)
        if abs(lag) > 1:
            raise WrongTiming(track, channel, i, lag)
    return max(abs(row[-1]) for row in rows)

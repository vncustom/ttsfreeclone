"""PCM helpers: everything is mono, 16-bit, 24 kHz, held in numpy int16 arrays."""
import lameenc
import miniaudio
import numpy as np

RATE = 24000


def decode_mp3(data: bytes) -> np.ndarray:
    d = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=RATE)
    return np.frombuffer(d.samples.tobytes(), dtype=np.int16).copy()


def from_bytes(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).copy()


def silence(ms: float) -> np.ndarray:
    return np.zeros(max(0, int(RATE * ms / 1000)), dtype=np.int16)


def seconds(a: np.ndarray) -> float:
    return len(a) / RATE


def gain(a: np.ndarray, volume: int) -> np.ndarray:
    if volume == 100:
        return a
    return np.clip(a.astype(np.float32) * (volume / 100), -32768, 32767).astype(np.int16)


def trim_silence(a: np.ndarray, threshold: int = 150) -> np.ndarray:
    """Strip leading/trailing near-silence, keeping 30 ms either side."""
    loud = np.nonzero(np.abs(a.astype(np.int32)) >= threshold)[0]
    if not len(loud):
        return a[:0]
    pad = RATE * 3 // 100
    return a[max(0, loud[0] - pad):min(len(a), loud[-1] + pad)]


def concat(parts: list[np.ndarray]) -> np.ndarray:
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)


def split_at_pauses(a: np.ndarray, weights: list[int]) -> list[np.ndarray]:
    """Cut one recording of several lines (read with a pause between them) into len(weights) parts.
    Picks the pauses that are long and lie near where the text lengths say each line should end."""
    n = len(weights)
    if n <= 1:
        return [trim_silence(a)]
    frame = RATE // 50                                   # 20 ms
    m = len(a) // frame
    if m < n * 3:
        return [trim_silence(a)] + [a[:0]] * (n - 1)
    rms = np.sqrt((a[:m * frame].astype(np.float32).reshape(m, frame) ** 2).mean(axis=1))
    quiet = rms < max(150.0, 0.05 * float(np.percentile(rms, 90)))
    loud = np.nonzero(~quiet)[0]
    if not len(loud):
        return [a[:0]] * n
    s0, s1 = int(loud[0]), int(loud[-1])
    # pause runs strictly inside the speech: (centre frame, length in frames)
    runs, i = [], s0
    while i <= s1:
        if quiet[i]:
            j = i
            while j <= s1 and quiet[j]:
                j += 1
            if j - i >= 4:
                runs.append(((i + j) // 2, j - i))
            i = j
        else:
            i += 1
    total_w = sum(max(1, w) for w in weights)
    span = max(1, s1 - s0)
    cum, expected = 0, []
    for w in weights[:-1]:
        cum += max(1, w)
        expected.append(s0 + span * cum / total_w)
    cands = sorted(set(runs) | {(int(e), 0) for e in expected})   # fallback cut points always exist
    line = span / n
    k_cuts, c_n = n - 1, len(cands)

    def score(k, c):
        pos, ln = cands[c]
        return min(ln, 60) - 15 * abs(pos - expected[k]) / line

    best = [[-1e18] * c_n for _ in range(k_cuts)]
    back = [[-1] * c_n for _ in range(k_cuts)]
    for c in range(c_n):
        best[0][c] = score(0, c)
    for k in range(1, k_cuts):
        run_max, run_arg = -1e18, -1
        for c in range(c_n):
            if c > 0 and best[k - 1][c - 1] > run_max:
                run_max, run_arg = best[k - 1][c - 1], c - 1
            if run_arg >= 0:
                best[k][c] = run_max + score(k, c)
                back[k][c] = run_arg
    c = max(range(c_n), key=lambda x: best[k_cuts - 1][x])
    picks = []
    for k in range(k_cuts - 1, -1, -1):
        picks.append(cands[c][0])
        c = back[k][c]
    cuts = [0] + [p * frame for p in reversed(picks)] + [len(a)]
    return [trim_silence(a[cuts[i]:cuts[i + 1]]) for i in range(n)]


def to_mp3(a: np.ndarray, bitrate: int = 64) -> bytes:
    enc = lameenc.Encoder()
    enc.set_bit_rate(bitrate)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(2)
    return bytes(enc.encode(a.astype(np.int16).tobytes()) + enc.flush())

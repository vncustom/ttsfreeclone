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


def to_mp3(a: np.ndarray, bitrate: int = 64) -> bytes:
    enc = lameenc.Encoder()
    enc.set_bit_rate(bitrate)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(2)
    return bytes(enc.encode(a.astype(np.int16).tobytes()) + enc.flush())

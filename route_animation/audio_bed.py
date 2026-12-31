"""Ambient riding-sound beds and ITU-R BS.1770-4 loudness measurement for rendered route animations.

Every rendered animation carries a quiet, leveled sound bed (never digital silence), with Rec.709 color tags.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from route_animation.style_constants import AMBIENCE_LUFS, AMBIENCE_PEAK_DB, NO_SOUND_LUFS

SAMPLE_RATE = 48000
ABSOLUTE_GATE = -70.0
RELATIVE_GATE = -10.0
SILENCE_LUFS = -70.0

ASSETS = Path(__file__).resolve().parent / "assets"
DEFAULT_BED = ASSETS / "sound" / "riding_bed.ogg"
REC709 = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"


class AudioBedError(RuntimeError):
    pass


def _run(command: Sequence[str], **more: Any) -> subprocess.CompletedProcess:
    done = subprocess.run(list(command), capture_output=True, check=False, **more)
    if done.returncode != 0:
        raise AudioBedError(f"{command[0]} failed: {done.stderr.decode('utf-8', 'replace')[-600:]}")
    return done


def decode(path: Path | str, *, start: float | None = None, duration: float | None = None) -> np.ndarray:
    """Decode an audio/video file to float32 stereo at 48 kHz."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise AudioBedError("ffmpeg is not on PATH")
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(path)]
    if start is not None:
        command += ["-ss", f"{start:.6f}"]
    if duration is not None:
        command += ["-t", f"{duration:.6f}"]
    command += ["-vn", "-ac", "2", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"]
    done = subprocess.run(command, capture_output=True, check=False)
    if done.returncode != 0:
        raise AudioBedError(done.stderr.decode("utf-8", "replace")[-400:])
    samples = np.frombuffer(done.stdout, dtype=np.float32)
    return samples.reshape(-1, 2) if samples.size else np.zeros((0, 2), dtype=np.float32)


def _k_weight(samples: np.ndarray) -> np.ndarray:
    from scipy.signal import lfilter

    shelf_b = [1.53512485958697, -2.69169618940638, 1.19839281085285]
    shelf_a = [1.0, -1.69065929318241, 0.73248077421585]
    pass_b = [1.0, -2.0, 1.0]
    pass_a = [1.0, -1.99004745483398, 0.99007225036621]
    return lfilter(pass_b, pass_a, lfilter(shelf_b, shelf_a, samples, axis=0), axis=0)


def _block_powers(samples: np.ndarray, block_s: float = 0.4, hop_s: float = 0.1) -> np.ndarray:
    block = int(SAMPLE_RATE * block_s)
    hop = int(SAMPLE_RATE * hop_s)
    if len(samples) < block:
        if len(samples) == 0:
            return np.zeros(0)
        return np.array([float(np.mean(np.sum(samples**2, axis=1)))])
    squared = np.sum(samples**2, axis=1)
    total = np.concatenate([[0.0], np.cumsum(squared)])
    starts = np.arange(0, len(samples) - block + 1, hop)
    return (total[starts + block] - total[starts]) / block


def _to_lufs(power: float) -> float:
    return -0.691 + 10.0 * np.log10(power) if power > 0 else -120.0


def lufs(samples: np.ndarray) -> float:
    """ITU-R BS.1770-4 integrated loudness of float stereo samples. Silence reads -70."""
    if samples.size == 0:
        return SILENCE_LUFS
    powers = _block_powers(_k_weight(samples.astype(np.float64)))
    loud = powers[[_to_lufs(p) > ABSOLUTE_GATE for p in powers]] if len(powers) else powers
    if len(loud) == 0:
        return SILENCE_LUFS
    relative = _to_lufs(float(np.mean(loud))) + RELATIVE_GATE
    kept = loud[[_to_lufs(p) > relative for p in loud]]
    if len(kept) == 0:
        return SILENCE_LUFS
    return round(float(_to_lufs(float(np.mean(kept)))), 2)


def peak_db(samples: np.ndarray) -> float:
    """Sample peak in dBFS. Digital silence reads -120."""
    if samples.size == 0:
        return -120.0
    top = float(np.max(np.abs(samples)))
    return round(20.0 * np.log10(top), 2) if top > 0 else -120.0


def pink_noise(count: int, seed: int = 7) -> np.ndarray:
    """Deterministic stereo pink noise (fallback bed when no audio source is available)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((count, 2), dtype=np.float32)
    for channel in range(2):
        spectrum = np.fft.rfft(rng.standard_normal(count))
        scale = np.ones(len(spectrum))
        scale[1:] = 1.0 / np.sqrt(np.arange(1, len(spectrum)))
        scale[0] = 0.0
        wave = np.fft.irfft(spectrum * scale, n=count)
        out[:, channel] = (wave / max(1e-9, np.max(np.abs(wave)))).astype(np.float32)
    return out


def _hold_under(samples: np.ndarray, ceiling_db: float) -> np.ndarray:
    """Pull gain down smoothly around any peak above ``ceiling_db``."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d

    peak = np.max(np.abs(samples), axis=1)
    over = np.maximum(0.0, 20 * np.log10(np.maximum(peak, 1e-9)) - ceiling_db)
    if not np.any(over > 0):
        return samples
    look = int(0.010 * SAMPLE_RATE)
    held = maximum_filter1d(over, size=2 * look + 1, mode="nearest")
    smooth = uniform_filter1d(held, size=look + 1, mode="nearest")
    return (samples * (10 ** (-smooth / 20))[:, None]).astype(np.float32)


def steadiest_start(
    path: Path | str,
    seconds: float,
    *,
    scan_s: float = 900.0,
    avoid: Sequence[tuple[float, float]] = (),
    warn: list[str] | None = None,
) -> float:
    """Find the steadiest stretch of ``seconds`` in a recording, preferring stretches clear of ``avoid``."""
    rate = 8000
    done = _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-t", f"{scan_s:.3f}", "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"])
    mono = np.frombuffer(done.stdout, dtype=np.float32)
    block = rate // 2
    count = len(mono) // block
    need = int(math.ceil(seconds / 0.5))
    if count <= need:
        return 0.0
    level = 10 * np.log10(np.maximum(1e-12, (mono[: count * block].reshape(count, block) ** 2).mean(axis=1)))
    best, best_at = None, 0
    clean, clean_at = None, None
    for at in range(0, count - need, 2):
        window = level[at : at + need]
        if np.median(window) < -75.0:
            continue
        spread = float(window.std())
        if best is None or spread < best:
            best, best_at = spread, at
        start, end = at * 0.5, at * 0.5 + seconds
        if any(a < end and b > start for a, b in avoid):
            continue
        if clean is None or spread < clean:
            clean, clean_at = spread, at
    if clean_at is not None:
        return clean_at * 0.5
    if avoid and warn is not None:
        warn.append(
            f"{Path(path).name}: no {seconds:.1f} s stretch in its first {scan_s:.0f} s is clear of avoided spans; "
            f"using steadiest stretch at {best_at * 0.5:.1f} s"
        )
    return best_at * 0.5


def talk_spans(*files: Path | str | None, pad_s: float = 0.3) -> list[tuple[float, float]]:
    """Read speech spans from optional shots/words JSON files so beds avoid talking stretches."""
    spans: list[tuple[float, float]] = []
    for name in files:
        if not name or not Path(name).is_file():
            continue
        try:
            data = json.loads(Path(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows = data if isinstance(data, list) else data.get("shots") or data.get("words") or []
        for row in rows:
            if not isinstance(row, dict) or "start" not in row or "end" not in row:
                continue
            if "text" in row:
                spans.append((float(row["start"]) - pad_s, float(row["end"]) + pad_s))
            elif "talk" in str(row.get("category") or ""):
                spans.append((float(row["start"]), float(row["end"])))
    return sorted(spans)


def talk_beside(source: Path | str, warn: list[str] | None = None) -> list[tuple[float, float]]:
    """Check for optional ``shots.json`` / words JSON files beside an audio bed source."""
    folder = Path(source).parent
    words = next((folder / name for name in ("words_built.json", "words_agreed.json") if (folder / name).is_file()), None)
    if warn is not None and Path(source).suffix.lower() != ".wav" and not (folder / "shots.json").is_file():
        warn.append(
            f"{source} is a media file with no shots.json beside it: pass --bed-avoid with speech timings if it contains talk"
        )
    return talk_spans(folder / "shots.json", words)


def _loop(raw: np.ndarray, count: int) -> np.ndarray:
    """Return ``count`` stereo samples, crossfade-looping if shorter than needed."""
    if len(raw) >= count:
        return raw[:count].astype(np.float32).copy()
    cross = min(SAMPLE_RATE, len(raw) // 4)
    ramp = np.linspace(0.0, 1.0, cross, dtype=np.float32)[:, None]
    unit = raw[cross:].astype(np.float32).copy()
    unit[-cross:] = unit[-cross:] * (1 - ramp) + raw[:cross] * ramp
    repeats = int(math.ceil(count / len(unit))) + 1
    return np.tile(unit, (repeats, 1))[:count].copy()


def bed(
    seconds: float,
    out: Path | str,
    *,
    source: Path | str | None = None,
    start_s: float | None = None,
    level_lufs: float = AMBIENCE_LUFS,
    fade_in_s: float = 0.25,
    fade_out_s: float = 0.5,
    tail_s: float = 0.25,
    avoid: Sequence[tuple[float, float]] = (),
    warn: list[str] | None = None,
) -> Path:
    """Write a 48 kHz stereo 24-bit WAV sound bed leveled to ``level_lufs`` with peaks under ``AMBIENCE_PEAK_DB``."""
    import soundfile

    out = Path(out)
    count = int(round(seconds * SAMPLE_RATE))
    if count <= 0:
        raise AudioBedError("a bed needs a positive length")
    if source is None and DEFAULT_BED.exists():
        source = DEFAULT_BED
    if source is None:
        body = pink_noise(count)
    else:
        length = float(_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(source)]).stdout.decode().strip() or 0.0)
        if length > seconds + 2.0:
            at = steadiest_start(source, seconds, avoid=avoid, warn=warn) if start_s is None else start_s
            at = min(max(0.0, at), length - seconds)
            raw = decode(source, start=at, duration=seconds + 0.1)
        else:
            raw = decode(source)
        if len(raw) < SAMPLE_RATE // 2:
            raise AudioBedError(f"{source}: no sound to make a bed from")
        body = _loop(raw, count)
    measured = lufs(body)
    if measured <= NO_SOUND_LUFS - 10:
        body = pink_noise(count)
        measured = lufs(body)
    body = _hold_under((body * 10 ** ((level_lufs - measured) / 20)).astype(np.float32), AMBIENCE_PEAK_DB)
    rise = min(count // 2, int(fade_in_s * SAMPLE_RATE))
    fall = min(count // 2, int(fade_out_s * SAMPLE_RATE))
    if rise:
        body[:rise] *= np.linspace(0.0, 1.0, rise, dtype=np.float32)[:, None]
    if fall:
        body[count - fall :] *= np.linspace(1.0, 0.0, fall, dtype=np.float32)[:, None]
    whole = np.concatenate([body, np.zeros((int(tail_s * SAMPLE_RATE), 2), dtype=np.float32)])
    out.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(str(out), whole, SAMPLE_RATE, subtype="PCM_24")
    return out

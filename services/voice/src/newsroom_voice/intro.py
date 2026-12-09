"""Original show-open sting synthesized in code: riser, drums, brass-like fanfare and a big final hit."""

from __future__ import annotations

import numpy as np

RATE = 48000
SECONDS = 5.8
HIT_AT = 4.0
TARGET_LUFS = -14.0
CEILING = 10 ** (-1.2 / 20)
BPM = 128
D_MAJOR = (146.83, 220.0, 293.66, 369.99, 440.0, 587.33)

_K_SHELF = ([1.53512485958697, -2.69169618940638, 1.19839281085285],
            [1.0, -1.69065929318241, 0.73248077421585])
_K_HIPASS = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def _spectrum_filter(x: np.ndarray, gain) -> np.ndarray:
    spec = np.fft.rfft(x, n=len(x))
    freqs = np.fft.rfftfreq(len(x), 1 / RATE)
    return np.fft.irfft(spec * gain(freqs), n=len(x))


def _biquad_response(b: list[float], a: list[float], freqs: np.ndarray) -> np.ndarray:
    z = np.exp(-1j * 2 * np.pi * freqs / RATE)
    return (b[0] + b[1] * z + b[2] * z**2) / (a[0] + a[1] * z + a[2] * z**2)


def loudness(stereo: np.ndarray) -> float:
    """Approximate ITU-R BS.1770 integrated loudness (no gating) of a 48 kHz stereo signal."""
    total = 0.0
    for ch in range(stereo.shape[1]):
        y = _spectrum_filter(stereo[:, ch].astype(np.float64), lambda f: np.abs(
            _biquad_response(*_K_SHELF, f) * _biquad_response(*_K_HIPASS, f)))
        total += float(np.mean(y**2))
    return -0.691 + 10 * np.log10(max(total, 1e-12))


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * RATE)) / RATE


def _place(bus: np.ndarray, sig: np.ndarray, at: float, pan: float = 0.0, haas: float = 0.0) -> None:
    start = int(at * RATE)
    if start >= len(bus):
        return
    sig = sig[: len(bus) - start]
    left, right = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    d = int(haas * RATE)
    bus[start:start + len(sig), 0] += sig * left
    end = min(len(bus), start + d + len(sig))
    bus[start + d:end, 1] += sig[: end - start - d] * right


def _noise_band(rng: np.random.Generator, n: int, lo: float, hi: float) -> np.ndarray:
    white = rng.standard_normal(n)
    return _spectrum_filter(white, lambda f: ((f >= lo) & (f <= hi)).astype(float))


def _saw(freq: float, dur: float, bright_from: float, bright_to: float, detune=(0.0,)) -> np.ndarray:
    """Brass-like saw: harmonics fade in as the note opens up (a swelling lowpass)."""
    t = _t(dur)
    bright = np.linspace(bright_from, bright_to, len(t)) ** 1.0
    out = np.zeros(len(t))
    for cents in detune:
        f = freq * 2 ** (cents / 1200)
        for k in range(1, int(min(24, 9000 / f)) + 1):
            out += np.sin(2 * np.pi * f * k * t) / k * bright ** (k - 1)
    return out / len(detune)


def _env(n: int, attack: float, decay: float, release: float = 0.0) -> np.ndarray:
    t = np.arange(n) / RATE
    env = np.exp(-t * decay)
    a = max(1, int(attack * RATE))
    env[:a] *= np.linspace(0, 1, a)
    if release:
        r = int(release * RATE)
        env[-r:] *= np.linspace(1, 0, r)
    return env


def _kick(dur=0.5, f0=170.0, f1=45.0, decay=9.0) -> np.ndarray:
    t = _t(dur)
    phase = 2 * np.pi * (f1 * t + (f0 - f1) / 38.0 * (1 - np.exp(-38.0 * t)))
    click = np.exp(-t * 600) * np.sin(2 * np.pi * 2400 * t) * 0.25
    return (np.sin(phase) * _env(len(t), 0.002, decay) + click)


def _snare(rng: np.random.Generator, dur=0.28) -> np.ndarray:
    t = _t(dur)
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30)
    return body * 0.5 + _noise_band(rng, len(t), 1800, 9000) * np.exp(-t * 16) * 0.5


def _convolve(x: np.ndarray, ir: np.ndarray) -> np.ndarray:
    n = len(x) + len(ir)
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(ir, n), n)[: len(x)]


def _reverb(bus: np.ndarray, rng: np.random.Generator, seconds: float = 1.9) -> np.ndarray:
    t = _t(seconds)
    out = np.zeros_like(bus)
    for ch in range(2):
        ir = _noise_band(rng, len(t), 120, 6500) * np.exp(-t * 3.3)
        ir[: int(0.018 * RATE)] = 0
        ir *= np.linspace(0.0, 1.0, len(t)) ** 0.15
        out[:, ch] = _convolve(bus[:, ch], ir / np.sqrt(np.sum(ir**2)))
    return out


def _echo(bus: np.ndarray, delay: float, feedback: float, taps: int = 4) -> np.ndarray:
    out = bus.copy()
    d = int(delay * RATE)
    for i in range(1, taps + 1):
        gain = feedback**i
        shifted = np.roll(bus, d * i, axis=0)[:, ::-1] * gain
        shifted[: d * i] = 0
        out += shifted
    return out


def synth_intro_sting(seed: int = 11) -> np.ndarray:
    """Deterministic stereo 48 kHz sting, about 5.8 s, normalized to about -14 LUFS with peaks under -1 dBFS."""
    rng = np.random.default_rng(seed)
    n = int(SECONDS * RATE)
    dry = np.zeros((n, 2))
    wet = np.zeros((n, 2))
    beat = 60 / BPM

    rise_n = int(HIT_AT * RATE)
    t = np.arange(rise_n) / RATE
    swell = (t / HIT_AT) ** 2.2
    for ch in range(2):
        riser = np.zeros(rise_n)
        for i in range(9):
            lo = 220 * 1.55**i
            centre = 0.3 + i * 0.4
            weight = np.exp(-((t - centre) / 0.9) ** 2)
            riser += _noise_band(rng, rise_n, lo, lo * 1.55) * weight
        dry[:rise_n, ch] += riser * swell * 0.55
    sweep = 2 * np.pi * np.cumsum(73.42 * 2 ** (t / HIT_AT * 1.0)) / RATE
    drone = (np.sin(sweep) + 0.4 * np.sin(1.5 * sweep)) * swell * np.clip((HIT_AT - t) * 40, 0, 1)
    dry[:rise_n] += (drone * 0.34)[:, None]

    for i, at in enumerate([0.0, 1.0, 1.5, 2.0, 2.5, 3.0, 3.25, 3.5, 3.625, 3.75, 3.875]):
        level = 0.35 + 0.4 * min(1.0, at / 3.5)
        _place(dry, _kick(f0=150 + 20 * i) * level, at)
    for at in [2.0, 2.5, 3.0, 3.25, 3.5, 3.625, 3.75, 3.875]:
        snare = _snare(rng) * (0.25 + 0.35 * at / 4)
        _place(dry, snare, at, pan=0.1)
        _place(wet, snare * 0.5, at, pan=-0.1)

    arp = np.zeros((n, 2))
    pitches = [293.66, 369.99, 440.0, 587.33, 739.99, 880.0, 1174.66]
    step = beat / 4
    k = 0
    at = 0.5
    while at < HIT_AT - 0.1:
        f = pitches[(k % 4) + min(3, k // 5)]
        dur = 0.32
        pluck = _saw(f, dur, 0.82, 0.25, detune=(-7, 7)) * _env(int(dur * RATE), 0.003, 11.0)
        _place(arp, pluck * (0.1 + 0.16 * at / HIT_AT), at, pan=-0.55 if k % 2 else 0.55)
        at += step
        k += 1
    arp = _echo(arp, step * 3, 0.42)
    dry += arp * 0.75
    wet += arp * 0.5

    motif = [(2.0, 293.66), (2.25, 369.99), (2.5, 440.0), (2.75, 493.88), (3.0, 587.33),
             (3.25, 659.26), (3.5, 739.99), (3.75, 880.0)]
    for i, (when, f) in enumerate(motif):
        dur = 0.3 if i < 7 else 0.26
        for mult, gain in ((1.0, 0.22), (0.5, 0.14)):
            note = _saw(f * mult, dur, 0.35, 0.9, detune=(-9, 0, 9)) * _env(int(dur * RATE), 0.035, 3.0, 0.05)
            level = gain * (0.7 + 0.3 * i / 7)
            _place(dry, note * level, when, pan=-0.2, haas=0.011)
            _place(wet, note * level * 0.7, when, pan=0.2)

    cym_n = int(0.8 * RATE)
    for ch in range(2):
        swell_noise = _noise_band(rng, cym_n, 3500, 16000) * np.linspace(0, 1, cym_n) ** 3
        s = int((HIT_AT - 0.8) * RATE)
        dry[s:s + cym_n, ch] += swell_noise * 0.3

    for freq, gain in zip(D_MAJOR, (0.2, 0.15, 0.2, 0.16, 0.17, 0.15), strict=True):
        dur = SECONDS - HIT_AT
        chord = _saw(freq, dur, 0.96, 0.35, detune=(-8, 0, 8)) * _env(int(dur * RATE), 0.018, 1.7, 0.4)
        _place(dry, chord * gain, HIT_AT, pan=-0.3, haas=0.009)
        _place(wet, chord * gain, HIT_AT, pan=0.3)
    boom_t = _t(2.2)
    boom = np.sin(2 * np.pi * (36 * boom_t + 30 * (1 - np.exp(-6 * boom_t)) / 6)) * _env(len(boom_t), 0.004, 2.4)
    _place(dry, boom * 0.75, HIT_AT)
    _place(dry, _kick(0.6, 120, 40, 7.0) * 0.9, HIT_AT)
    _place(dry, _snare(rng, 0.4) * 0.7, HIT_AT)
    crash_n = int(1.7 * RATE)
    ct = np.arange(crash_n) / RATE
    for ch in range(2):
        crash = _noise_band(rng, crash_n, 2500, 17000) * np.exp(-ct * 2.6)
        dry[int(HIT_AT * RATE):int(HIT_AT * RATE) + crash_n, ch] += crash[: n - int(HIT_AT * RATE)] * 0.28
    for freq, gain in ((1174.66, 0.07), (1760.0, 0.05), (2349.3, 0.04)):
        bell = np.sin(2 * np.pi * freq * _t(1.6)) * _env(int(1.6 * RATE), 0.002, 2.8)
        _place(wet, bell * gain, HIT_AT + 0.02, pan=0.5 if freq < 2000 else -0.5)

    mix = dry + 0.45 * _reverb(wet + 0.25 * dry, rng)
    mix = _spectrum_filter_stereo(mix, lambda f: np.clip(f / 35.0, 0, 1))
    mix[:int(0.003 * RATE)] *= np.linspace(0, 1, int(0.003 * RATE))[:, None]
    tail = int(0.3 * RATE)
    mix[-tail:] *= (np.linspace(1, 0, tail) ** 2)[:, None]
    return _master(mix).astype(np.float32)


def _spectrum_filter_stereo(x: np.ndarray, gain) -> np.ndarray:
    return np.stack([_spectrum_filter(x[:, c], gain) for c in range(2)], axis=1)


def _master(mix: np.ndarray) -> np.ndarray:
    gain = 10 ** (TARGET_LUFS / 20) / max(1e-6, 10 ** (loudness(mix) / 20))
    for _ in range(6):
        out = np.tanh(mix * gain * 0.9) / np.tanh(0.9)
        out = np.clip(out, -CEILING, CEILING)
        error = TARGET_LUFS - loudness(out)
        if abs(error) < 0.4:
            break
        gain *= 10 ** (error / 20)
    peak = float(np.max(np.abs(out)))
    return out * min(1.0, CEILING / peak) if peak else out


MAX_INTRO_SECONDS = 12.0


def load_intro(override: str = "") -> np.ndarray:
    """The show-open music as 48 kHz stereo: INTRO_MUSIC_PATH if set, else the committed sting."""
    from pathlib import Path

    import soundfile as sf
    from newsroom_core.config import ROOT

    path = Path(override) if override else ROOT / "brand" / "audio" / "intro-sting.wav"
    if not path.exists():
        if override:
            raise FileNotFoundError(f"INTRO_MUSIC_PATH {override} does not exist")
        return synth_intro_sting()
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    data = data[:, :2]
    if rate != RATE:
        n = round(len(data) * RATE / rate)
        grid = np.linspace(0, len(data) - 1, n)
        data = np.stack([np.interp(grid, np.arange(len(data)), data[:, c]) for c in range(2)], axis=1)
    data = data[: int(MAX_INTRO_SECONDS * RATE)].astype(np.float32)
    tail = min(len(data), int(0.25 * RATE))
    data[-tail:] *= np.linspace(1, 0, tail, dtype=np.float32)[:, None]
    return data

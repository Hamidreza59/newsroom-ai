from __future__ import annotations

import io
import logging
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar, Protocol

import numpy as np
import soundfile as sf
from newsroom_core.config import Settings
from newsroom_core.net import http_client

from newsroom_voice.speech import normalize_for_speech

log = logging.getLogger(__name__)

KOKORO_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
KOKORO_FILES = ["kokoro-v1.0.onnx", "voices-v1.0.bin"]
SAMPLE_RATE = 24000

POLLY_ENGINES = ("generative", "neural", "long-form")
POLLY_PRICE_PER_MILLION = {"generative": 30.0, "neural": 16.0, "long-form": 100.0}
POLLY_DEFAULT_VOICES = {"a": "Ruth", "b": "Matthew", "c": "Stephen"}
POLLY_MAX_CHARS = 3000
POLLY_RETRY_CODES = {
    "ThrottlingException", "TooManyRequestsException", "ServiceFailureException",
    "ServiceUnavailableException",
}
_KOKORO_VOICE_RE = re.compile(r"^[a-z]{2}_")
_CLAUSE_RE = re.compile(r"(?<=[,;:])\s+")


class TtsEngine(Protocol):
    name: str
    sample_rate: int

    def synth(self, text: str, speaker: str) -> np.ndarray: ...


def download_kokoro(models_dir: Path) -> None:
    models_dir.mkdir(parents=True, exist_ok=True)
    for name in KOKORO_FILES:
        target = models_dir / name
        if target.exists():
            continue
        log.info("downloading %s ...", name)
        tmp = target.with_suffix(".part")
        with http_client(timeout=600) as client, client.stream("GET", f"{KOKORO_RELEASE}/{name}") as r:
            r.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in r.iter_bytes(1 << 20):
                    fh.write(chunk)
        tmp.rename(target)


class KokoroTts:
    """Kokoro-82M (Apache-2.0) via ONNX: free, local, commercially usable voices."""

    sample_rate = SAMPLE_RATE

    def __init__(self, models_dir: Path, voices: dict[str, str], speed: float):
        from kokoro_onnx import Kokoro

        download_kokoro(models_dir)
        self.kokoro = Kokoro(str(models_dir / KOKORO_FILES[0]), str(models_dir / KOKORO_FILES[1]))
        self.voices, self.speed = voices, speed
        self.name = "kokoro:" + "+".join(voices.values())

    def synth(self, text: str, speaker: str) -> np.ndarray:
        samples, rate = self.kokoro.create(
            normalize_for_speech(text), voice=self.voices[speaker], speed=self.speed, lang="en-us"
        )
        if rate != self.sample_rate:
            raise RuntimeError(f"unexpected sample rate {rate}")
        return np.asarray(samples, dtype=np.float32)


def resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or len(audio) == 0:
        return audio
    n = round(len(audio) * dst / src)
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(
        np.float32)


def split_for_polly(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ""
    pieces = [w for clause in _CLAUSE_RE.split(text) for w in _words_within(clause, limit)]
    for piece in pieces:
        if current and len(current) + 1 + len(piece) > limit:
            chunks.append(current)
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


def _words_within(clause: str, limit: int) -> list[str]:
    if len(clause) <= limit:
        return [clause]
    out, current = [], ""
    for word in clause.split():
        for i in range(0, len(word), limit):
            piece = word[i: i + limit]
            if current and len(current) + 1 + len(piece) > limit:
                out.append(current)
                current = piece
            else:
                current = f"{current} {piece}".strip()
    return [*out, current] if current else out


class PollyTts:
    """Amazon Polly (opt-in, paid): natural voices; credentials come from the default boto3 chain."""

    sample_rate = SAMPLE_RATE
    max_chars = POLLY_MAX_CHARS
    max_attempts = 6

    def __init__(
        self,
        voices: dict[str, str],
        engine: str = "generative",
        region: str = "us-east-1",
        client: Any = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if engine not in POLLY_ENGINES:
            raise ValueError(f"unknown POLLY_ENGINE {engine!r}; use one of {', '.join(POLLY_ENGINES)}")
        if client is None:
            import boto3

            client = boto3.client("polly", region_name=region)
        self.client, self.engine, self.voices, self._sleep = client, engine, voices, sleep
        self.characters = 0
        self.name = f"polly:{engine}:" + "+".join(voices.values())

    def synth(self, text: str, speaker: str) -> np.ndarray:
        parts = [self._request(chunk, self.voices[speaker])
                 for chunk in split_for_polly(normalize_for_speech(text), self.max_chars)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)

    def _request(self, text: str, voice: str) -> np.ndarray:
        from botocore.exceptions import ClientError

        for attempt in range(self.max_attempts):
            try:
                resp = self.client.synthesize_speech(
                    Text=text, TextType="text", VoiceId=voice, Engine=self.engine,
                    OutputFormat="ogg_vorbis", SampleRate=str(self.sample_rate),
                )
                break
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code not in POLLY_RETRY_CODES or attempt == self.max_attempts - 1:
                    raise
                self._sleep(min(30.0, 0.5 * 2**attempt))
        self.characters += len(text)
        data, rate = sf.read(io.BytesIO(resp["AudioStream"].read()), dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        return resample(np.asarray(data, dtype=np.float32), rate, self.sample_rate)

    def usage(self) -> dict[str, Any]:
        price = POLLY_PRICE_PER_MILLION[self.engine]
        return {"tts_engine": self.engine, "tts_characters": self.characters,
                "estimated_cost_usd": round(self.characters * price / 1_000_000, 4)}


class SayTts:
    """macOS `say` — handy for quick local previews; not licensed for published content."""

    sample_rate = SAMPLE_RATE
    name = "macos-say"
    voices: ClassVar[dict[str, str]] = {"a": "Samantha", "b": "Daniel", "c": "Fred"}

    def synth(self, text: str, speaker: str) -> np.ndarray:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "s.wav"
            subprocess.run(
                ["say", "-v", self.voices.get(speaker, "Samantha"), "-o", str(out),
                 f"--data-format=LEI16@{SAMPLE_RATE}", normalize_for_speech(text)],
                check=True,
            )
            data, _ = sf.read(out, dtype="float32")
        return data


class SilentTts:
    """Silence sized like speech (2.6 words/s); for tests and dry runs."""

    sample_rate = SAMPLE_RATE
    name = "silent"

    def synth(self, text: str, speaker: str) -> np.ndarray:
        seconds = max(0.6, len(text.split()) / 2.6)
        return np.zeros(int(seconds * self.sample_rate), dtype=np.float32)


def make_tts(settings: Settings) -> TtsEngine:
    match settings.tts_provider:
        case "kokoro":
            return KokoroTts(
                settings.models_dir,
                {"a": settings.anchor_a_voice, "b": settings.anchor_b_voice,
                 "c": settings.anchor_c_voice},
                settings.kokoro_speed,
            )
        case "polly":
            fallback = POLLY_DEFAULT_VOICES
            voices = {
                key: voice if not _KOKORO_VOICE_RE.match(voice) else fallback[key]
                for key, voice in (("a", settings.anchor_a_voice), ("b", settings.anchor_b_voice),
                                   ("c", settings.anchor_c_voice))
            }
            return PollyTts(voices, settings.polly_engine, settings.polly_region)
        case "say":
            return SayTts()
        case "silent":
            return SilentTts()
    raise ValueError(f"unknown TTS_PROVIDER {settings.tts_provider!r}")

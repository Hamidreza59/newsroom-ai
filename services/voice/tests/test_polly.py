import io

import numpy as np
import pytest
import soundfile as sf
from botocore.exceptions import ClientError
from newsroom_core.config import Settings
from newsroom_voice.tts import KokoroTts, PollyTts, make_tts, resample, split_for_polly


def ogg(seconds: float, rate: int = 24000) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    buf = io.BytesIO()
    sf.write(buf, (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), rate,
             format="OGG", subtype="VORBIS")
    return buf.getvalue()


class FakePolly:
    def __init__(self, seconds=1.0, rate=24000, failures=()):
        self.calls, self.seconds, self.rate, self.failures = [], seconds, rate, list(failures)

    def synthesize_speech(self, **kwargs):
        self.calls.append(kwargs)
        if self.failures:
            raise ClientError({"Error": {"Code": self.failures.pop(0), "Message": "x"}},
                              "SynthesizeSpeech")
        return {"AudioStream": io.BytesIO(ogg(self.seconds, self.rate))}


def make(client, **kw):
    return PollyTts({"a": "Ruth", "b": "Matthew"}, client=client, sleep=lambda _: None, **kw)


def test_voice_mapping_and_request_shape():
    client = FakePolly()
    tts = make(client)
    tts.synth("Hello there.", "a")
    tts.synth("Hi back.", "b")
    assert [c["VoiceId"] for c in client.calls] == ["Ruth", "Matthew"]
    assert client.calls[0]["Engine"] == "generative"
    assert client.calls[0]["OutputFormat"] == "ogg_vorbis"
    assert client.calls[0]["SampleRate"] == "24000"
    assert client.calls[0]["TextType"] == "text"


def test_decoded_audio_length_and_dtype():
    audio = make(FakePolly(seconds=1.5)).synth("Hello.", "a")
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert abs(len(audio) / 24000 - 1.5) < 0.05


def test_resamples_to_service_rate():
    audio = make(FakePolly(seconds=1.0, rate=16000)).synth("Hello.", "a")
    assert abs(len(audio) - 24000) <= 2
    assert len(resample(np.ones(16000, dtype=np.float32), 16000, 24000)) == 24000


def test_long_sentence_is_split_and_counted():
    client = FakePolly(seconds=0.5)
    tts = make(client)
    tts.max_chars = 50
    text = ", ".join(["this clause has some words in it"] * 6) + "."
    audio = tts.synth(text, "b")
    assert len(client.calls) > 1
    assert all(len(c["Text"]) <= 50 for c in client.calls)
    assert tts.characters == sum(len(c["Text"]) for c in client.calls)
    assert abs(len(audio) / 24000 - 0.5 * len(client.calls)) < 0.1 * len(client.calls)


def test_split_handles_unbroken_text():
    chunks = split_for_polly("x" * 130, 50)
    assert [len(c) for c in chunks] == [50, 50, 30]
    assert split_for_polly("short", 50) == ["short"]


def test_character_count_and_cost():
    tts = make(FakePolly(), engine="neural")
    tts.synth("Twenty chars exactly", "a")
    usage = tts.usage()
    assert usage == {"tts_engine": "neural", "tts_characters": 20, "estimated_cost_usd": 0.0003}


def test_retries_throttling_then_succeeds():
    client = FakePolly(failures=["ThrottlingException", "ThrottlingException"])
    tts = make(client)
    assert len(tts.synth("Hello.", "a")) > 0
    assert len(client.calls) == 3
    assert tts.characters == len("Hello.")


def test_non_retryable_error_raises():
    with pytest.raises(ClientError):
        make(FakePolly(failures=["InvalidSsmlException"])).synth("Hello.", "a")


def test_rejects_unknown_engine():
    with pytest.raises(ValueError):
        make(FakePolly(), engine="standard")


def test_provider_selection(monkeypatch):
    monkeypatch.setattr("boto3.client", lambda *a, **k: FakePolly())
    settings = Settings()
    settings.tts_provider = "polly"
    tts = make_tts(settings)
    assert isinstance(tts, PollyTts)
    assert tts.voices == {"a": "Ruth", "b": "Matthew", "c": "Stephen"}
    assert tts.engine == "generative"


def test_provider_uses_explicit_polly_voices(monkeypatch):
    monkeypatch.setattr("boto3.client", lambda *a, **k: FakePolly())
    settings = Settings()
    settings.tts_provider = "polly"
    settings.anchor_a_voice, settings.anchor_b_voice = "Joanna", "Stephen"
    assert make_tts(settings).voices == {"a": "Joanna", "b": "Stephen", "c": "Stephen"}


def test_theo_voice_is_configurable_and_kokoro_default(monkeypatch):
    monkeypatch.delenv("ANCHOR_C_VOICE", raising=False)
    monkeypatch.delenv("ANCHOR_C_NAME", raising=False)
    settings = Settings()
    assert (settings.anchor_c_name, settings.anchor_c_voice) == ("Theo", "bm_george")
    monkeypatch.setattr("boto3.client", lambda *a, **k: FakePolly())
    settings.tts_provider, settings.anchor_c_voice = "polly", "Gregory"
    assert make_tts(settings).voices["c"] == "Gregory"


def test_kokoro_remains_default(monkeypatch):
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    assert Settings().tts_provider == "kokoro"
    assert not issubclass(PollyTts, KokoroTts)


def test_region_fallback(monkeypatch):
    monkeypatch.delenv("POLLY_REGION", raising=False)
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    assert Settings().polly_region == "us-west-2"
    monkeypatch.setenv("POLLY_REGION", "eu-west-2")
    assert Settings().polly_region == "eu-west-2"
    monkeypatch.delenv("POLLY_REGION")
    monkeypatch.delenv("AWS_REGION")
    assert Settings().polly_region == "us-east-1"

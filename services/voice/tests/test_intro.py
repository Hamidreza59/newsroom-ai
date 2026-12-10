import numpy as np
import soundfile as sf
from newsroom_core.config import ROOT, Settings
from newsroom_core.models import Line, MarketBrief, MarketSnapshot, ShowScript
from newsroom_voice.intro import RATE, SECONDS, load_intro, loudness, synth_intro_sting
from newsroom_voice.producer import Producer
from newsroom_voice.tts import SilentTts

PEAK_LIMIT = 10 ** (-1.0 / 20)


def test_sting_is_deterministic_stereo_and_mastered():
    a = synth_intro_sting()
    assert np.array_equal(a, synth_intro_sting())
    assert a.shape == (int(SECONDS * RATE), 2) and 5.0 <= len(a) / RATE <= 6.5
    assert np.max(np.abs(a)) <= PEAK_LIMIT
    assert -15.5 <= loudness(a) <= -12.5
    assert not np.allclose(a[:, 0], a[:, 1]) and np.abs(a[-100:]).max() < 1e-3
    assert abs(a[0]).max() < 1e-3


def test_committed_asset_matches_the_synth():
    data, rate = sf.read(ROOT / "brand" / "audio" / "intro-sting.wav", dtype="float32")
    assert rate == RATE and data.shape == synth_intro_sting().shape
    assert np.abs(data - synth_intro_sting()).max() < 2e-4


def test_override_path_replaces_the_default(tmp_path):
    clip = tmp_path / "licensed.wav"
    sf.write(clip, np.full((24000, 1), 0.1, dtype=np.float32), 24000)
    custom = load_intro(str(clip))
    assert custom.shape[1] == 2 and abs(len(custom) / RATE - 1.0) < 0.01
    assert len(load_intro()) == int(SECONDS * RATE)


def build(settings):
    line = [Line(speaker="a", text="Hello there.")]
    script = ShowScript(intro=line, market=MarketBrief(headline="h", lines=line, bullets=[]),
                        stories=[], outro=line)
    snap = MarketSnapshot(as_of="2026-12-09", indices=[], watchlist=[])
    from datetime import date
    return Producer(settings, SilentTts()).build(script, snap, date(2026, 12, 9))


def test_scenes_and_captions_are_offset_by_the_open(monkeypatch):
    monkeypatch.delenv("INTRO_MUSIC_PATH", raising=False)
    episode = build(Settings())
    open_scene, nxt = episode.scenes[0], episode.scenes[1]
    assert open_scene.type == "open" and open_scene.start_frame == 0
    assert open_scene.duration_in_frames == round(SECONDS * 30) and nxt.start_frame == open_scene.duration_in_frames
    assert all(c.start_frame >= open_scene.duration_in_frames for c in episode.captions)
    assert "0:00 Intro" in episode.youtube.description
    assert "Open" not in episode.youtube.description.split("Chapters")[1].split("Sources")[0]


def test_override_changes_the_open_length(tmp_path, monkeypatch):
    clip = tmp_path / "track.wav"
    sf.write(clip, np.zeros((RATE * 3, 2), dtype=np.float32), RATE)
    settings = Settings()
    settings.intro_music_path = str(clip)
    assert build(settings).scenes[0].duration_in_frames == 90

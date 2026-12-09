"""Regenerate brand/audio/intro-sting.wav, the show-open sting synthesized in code."""

import soundfile as sf
from newsroom_core.config import ROOT
from newsroom_voice.intro import RATE, loudness, synth_intro_sting

path = ROOT / "brand" / "audio" / "intro-sting.wav"
path.parent.mkdir(parents=True, exist_ok=True)
audio = synth_intro_sting()
sf.write(path, audio, RATE, subtype="PCM_16")
print(f"wrote {path} ({len(audio) / RATE:.2f}s, {loudness(audio):.1f} LUFS, "
      f"peak {abs(audio).max():.3f})")

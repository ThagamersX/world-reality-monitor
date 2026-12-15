"""
WRM video - voice-over (text to speech), 100% local and free.

Uses Piper (https://github.com/OHF-Voice/piper1-gpl) with the British English voice
"en_GB-cori-high" (trained on LibriVox recordings, dataset licence: public domain,
so commercial use is allowed). Runs on the CPU of your own PC,
no account, no internet once the voice is downloaded.

Test mode (--test) makes silent audio of the right length, so the rest of the
pipeline can be checked without a voice.
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOICES_DIR = HERE / "stemmen"
DEFAULT_VOICE = "en_GB-cori-high"
RATE_TEST = 22050
SPEED = 0.95            # < 1 = a bit faster than normal, suits short videos
PAUSE_S = 0.30          # silence between two sentences


class VoiceMissing(RuntimeError):
    pass


def _import_piper():
    try:
        from piper_tts import PiperVoice, SynthesisConfig  # piper >= 1.9
    except ImportError:
        try:
            from piper import PiperVoice, SynthesisConfig  # older name
        except ImportError as exc:
            raise VoiceMissing("Piper is niet geinstalleerd. Dubbelklik eerst INSTALLEER.bat.") from exc
    return PiperVoice, SynthesisConfig


def clean_for_speech(text: str) -> str:
    """Removes things a voice should not read aloud (links, markdown, hashtags, emoji)."""
    t = re.sub(r"https?://\S+", "", text)
    t = re.sub(r"[*_#`>|\[\]]", "", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", t)
    t = t.replace("&", " and ").replace("%", " percent")
    return re.sub(r"\s+", " ", t).strip()


class Speaker:
    """speak(text, path) writes a WAV file and returns its length in seconds."""

    def __init__(self, voice: str = DEFAULT_VOICE, test: bool = False):
        self.test = test
        self.voice_name = "testmodus (stil)" if test else voice
        if test:
            return
        model = VOICES_DIR / f"{voice}.onnx"
        if not model.exists():
            raise VoiceMissing(f"Stem {voice} niet gevonden in {VOICES_DIR}. Dubbelklik eerst INSTALLEER.bat.")
        PiperVoice, SynthesisConfig = _import_piper()
        self._voice = PiperVoice.load(str(model))
        self._cfg = SynthesisConfig(length_scale=SPEED)

    def speak(self, text: str, path: Path) -> float:
        text = clean_for_speech(text)
        if self.test:
            seconds = max(1.2, len(text) / 15.0)   # about 15 characters per second
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(RATE_TEST)
                wf.writeframes(b"\x00\x00" * int(seconds * RATE_TEST))
            return seconds
        with wave.open(str(path), "wb") as wf:
            self._voice.synthesize_wav(text, wf, syn_config=self._cfg)
        return wav_seconds(path)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def join_wavs(parts: list[Path], out: Path, pause_s: float = PAUSE_S, lead_in_s: float = 0.4,
              tail_s: float = 1.2) -> list[tuple[float, float]]:
    """Glues the sentences together with short pauses. Returns (start, end) of each part."""
    spans, t = [], lead_in_s
    params = None
    frames = []
    for p in parts:
        with wave.open(str(p), "rb") as wf:
            if params is None:
                params = wf.getparams()
            frames.append(wf.readframes(wf.getnframes()))
    rate, width, ch = params.framerate, params.sampwidth, params.nchannels
    silence = lambda s: b"\x00" * (int(s * rate) * width * ch)  # noqa: E731
    data = [silence(lead_in_s)]
    for i, f in enumerate(frames):
        dur = len(f) / (rate * width * ch)
        spans.append((t, t + dur))
        data.append(f)
        t += dur
        gap = pause_s if i < len(frames) - 1 else tail_s
        data.append(silence(gap))
        t += gap
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(b"".join(data))
    return spans

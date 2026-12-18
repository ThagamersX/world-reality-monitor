"""
Globe Watch Now video - voice-over, 100% local and free.

Three ways to get the voice, best first:
1. YOUR OWN VOICE: record it in the review screen (keurscherm). Sounds the most human by far.
2. Kokoro (https://github.com/thewh1teagle/kokoro-onnx): a natural-sounding open model
   (Kokoro-82M, Apache-2.0 licence, commercial use allowed). Default voice "af_heart".
3. Piper with "en_GB-cori-high" (dataset public domain) as a fallback if Kokoro is missing.

Test mode (--test) makes silent audio of the right length, so the rest can be checked without a voice.
"""
from __future__ import annotations

import os
import re
import subprocess
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOICES_DIR = HERE / "stemmen"
KOKORO_MODEL = VOICES_DIR / "kokoro-v1.0.onnx"
KOKORO_VOICES = VOICES_DIR / "voices-v1.0.bin"
KOKORO_VOICE = os.environ.get("WRM_VOICE", "af_heart")     # also good: am_michael, bf_emma, bm_george
KOKORO_SPEED = float(os.environ.get("WRM_VOICE_SPEED", "1.0"))
PIPER_VOICE = "en_GB-cori-high"
RATE_TEST = 24000


class VoiceMissing(RuntimeError):
    pass


def clean_for_speech(text: str) -> str:
    """Removes things a voice should not read aloud (links, markdown, hashtags, emoji)."""
    t = re.sub(r"https?://\S+", "", text)
    t = re.sub(r"[*_#`>|\[\]]", "", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", "", t)
    t = t.replace("&", " and ").replace("%", " percent")
    return re.sub(r"\s+", " ", t).strip()


def _write_wav(path: Path, samples_int16: bytes, rate: int) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(samples_int16)


class Speaker:
    """speak(text, path) writes a WAV file and returns its length in seconds."""

    def __init__(self, test: bool = False, engine: str | None = None):
        self.test = test
        engine = engine or os.environ.get("WRM_VOICE_ENGINE", "auto")
        if test:
            self.engine, self.voice_name = "test", "testmodus (stil)"
            return
        errors = []
        if engine in ("auto", "kokoro"):
            try:
                from kokoro_onnx import Kokoro
                if not (KOKORO_MODEL.exists() and KOKORO_VOICES.exists()):
                    raise VoiceMissing("Kokoro-bestanden ontbreken in de map stemmen")
                self._kokoro = Kokoro(str(KOKORO_MODEL), str(KOKORO_VOICES))
                self.engine, self.voice_name = "kokoro", f"Kokoro {KOKORO_VOICE}"
                return
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Kokoro: {exc}")
        if engine in ("auto", "piper"):
            try:
                try:
                    from piper_tts import PiperVoice, SynthesisConfig
                except ImportError:
                    from piper import PiperVoice, SynthesisConfig
                model = VOICES_DIR / f"{PIPER_VOICE}.onnx"
                if not model.exists():
                    raise VoiceMissing(f"{model.name} ontbreekt")
                self._piper = PiperVoice.load(str(model))
                self._piper_cfg = SynthesisConfig(length_scale=0.95)
                self.engine, self.voice_name = "piper", f"Piper {PIPER_VOICE}"
                if engine == "auto":
                    print("[INFO] Kokoro niet gevonden, Piper-stem gebruikt (klinkt minder natuurlijk).")
                return
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Piper: {exc}")
        raise VoiceMissing("Geen stem gevonden. Dubbelklik eerst INSTALLEER.bat. (" + "; ".join(errors) + ")")

    def speak(self, text: str, path: Path) -> float:
        text = clean_for_speech(text)
        if self.engine == "test":
            seconds = max(1.2, len(text) / 15.0)   # about 15 characters per second
            _write_wav(path, b"\x00\x00" * int(seconds * RATE_TEST), RATE_TEST)
            return seconds
        if self.engine == "kokoro":
            import numpy as np
            samples, rate = self._kokoro.create(text, voice=KOKORO_VOICE, speed=KOKORO_SPEED, lang="en-us")
            pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()
            _write_wav(path, pcm, rate)
            return wav_seconds(path)
        with wave.open(str(path), "wb") as wf:
            self._piper.synthesize_wav(text, wf, syn_config=self._piper_cfg)
        return wav_seconds(path)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def pause_after(sentence: str) -> float:
    """A person breathes a bit longer after a full stop or question than after a comma-like ending."""
    s = sentence.rstrip()
    if s.endswith("?"):
        return 0.46
    if s.endswith((".", "!")):
        return 0.38
    return 0.28


def join_wavs(parts: list[Path], out: Path, lines: list[str] | None = None, lead_in_s: float = 0.35,
              tail_s: float = 2.0) -> list[tuple[float, float]]:
    """Glues the sentences together with natural pauses. Returns (start, end) of each part."""
    spans, t = [], lead_in_s
    params = None
    frames = []
    for p in parts:
        with wave.open(str(p), "rb") as wf:
            if params is None:
                params = wf.getparams()
            frames.append(wf.readframes(wf.getnframes()))
    rate, width, ch = params.framerate, params.sampwidth, params.nchannels

    def silence(s: float) -> bytes:
        return b"\x00" * (int(s * rate) * width * ch)

    data = [silence(lead_in_s)]
    for i, f in enumerate(frames):
        dur = len(f) / (rate * width * ch)
        spans.append((t, t + dur))
        data.append(f)
        t += dur
        gap = tail_s if i == len(frames) - 1 else pause_after((lines or [""] * len(frames))[i])
        data.append(silence(gap))
        t += gap
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(b"".join(data))
    return spans


# ---------------------------------------------------------------------------
# Your own voice (recorded in the review screen)
# ---------------------------------------------------------------------------
def prepare_recording(src: Path, out: Path, ffmpeg: str, lead_in_s: float = 0.35, tail_s: float = 2.0) -> float:
    """Cleans a microphone recording: mono, light noise reduction, silence at start/end cut,
    then a short lead-in and a tail for the end card. Returns the length in seconds."""
    filt = ("highpass=f=80,afftdn=nf=-25,"
            "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
            "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse,"
            f"adelay={int(lead_in_s * 1000)},apad=pad_dur={tail_s}")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "44100",
                    "-af", filt, str(out)], check=True)
    return wav_seconds(out)


def speech_pauses(wav: Path, ffmpeg: str) -> list[tuple[float, float]]:
    """Where the speaker pauses (start, end), found with ffmpeg's silencedetect."""
    r = subprocess.run([ffmpeg, "-i", str(wav), "-af", "silencedetect=noise=-38dB:d=0.25", "-f", "null", "-"],
                       capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(starts, ends))


def align_lines(lines: list[str], pauses: list[tuple[float, float]], speech_start: float,
                speech_end: float) -> list[tuple[float, float]]:
    """Gives each sentence a (start, end) in the recording. Each sentence boundary is put on the pause that
    is closest to where it would be if the speaker talked at an even pace."""
    total = sum(len(l) for l in lines) or 1
    length = max(0.1, speech_end - speech_start)
    mids = [(a + b) / 2 for a, b in pauses if speech_start < (a + b) / 2 < speech_end]
    bounds, acc, used = [speech_start], 0, set()
    for line in lines[:-1]:
        acc += len(line)
        guess = speech_start + length * acc / total
        best = None
        for j, m in enumerate(mids):
            if j in used or m <= bounds[-1] + 0.3:
                continue
            if best is None or abs(m - guess) < abs(mids[best] - guess):
                best = j
        if best is not None and abs(mids[best] - guess) < length * 0.25:
            used.add(best)
            bounds.append(mids[best])
        else:
            bounds.append(max(guess, bounds[-1] + 0.3))
    bounds.append(speech_end)
    return [(bounds[i], bounds[i + 1]) for i in range(len(lines))]

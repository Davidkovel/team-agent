"""The Farol's second ear (17 Dec, Marco: «não me ouves bem»). Apple's on-device recognition in pt-PT loses words and
repeats pieces in long talk; it still shows the text live and finds the end of the sentence, and what he actually said is
written by Whisper large-v3-turbo on this Mac (mlx, Apple Silicon; nothing leaves the computer). Without mlx_whisper
(Windows, Intel) this answers nothing and the Mac keeps its own text."""
import asyncio
import io
import logging
import wave
from concurrent.futures import ThreadPoolExecutor

from . import farol as F

log = logging.getLogger("team.farol")
MODEL = "mlx-community/whisper-large-v3-turbo"
# the words of this house, so a «widget» is not heard as something else
WORDS = ("Ó Farol, tipo, mano, abre o widget e pede ao Claude. O Marco, o Tomás, o David e o Kovel: a Auto Toma, a Ten Fold, "
         "a Baredesk, a Face Twin, a AMG, o Hub, a loja Etsy, o stand, o Mercedes. Faz push no GitHub, estás a ver?")
_ONE = ThreadPoolExecutor(max_workers=1, thread_name_prefix="farol-ear")   # mlx wants its calls on one thread


def samples(data: bytes):
    """A 16-bit mono WAV as floats at 16 kHz, or None if it is not that."""
    import numpy as np
    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                return None
            rate, frames = w.getframerate(), w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return None
    a = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768
    if rate != 16000 and len(a):
        a = np.interp(np.arange(0, len(a), rate / 16000), np.arange(len(a)), a).astype(np.float32)
    return a


def _write(data: bytes) -> str:
    try:
        import mlx_whisper
    except ImportError:
        return ""
    a = samples(data)
    if a is None or len(a) < 4000:
        return ""
    r = mlx_whisper.transcribe(a, path_or_hf_repo=MODEL, language="pt", condition_on_previous_text=False,
                               temperature=0.0, initial_prompt=F.named(WORDS), without_timestamps=True)
    # a breath or a door is not a sentence: Whisper invents one for it, and says it was probably no speech
    kept = [s["text"].strip() for s in r.get("segments", []) if s.get("no_speech_prob", 0) < 0.6]
    return " ".join(t for t in kept if t).strip()


async def hear(data: bytes) -> str:
    try:
        return await asyncio.get_running_loop().run_in_executor(_ONE, _write, data)
    except Exception as e:  # noqa: BLE001 — the Mac keeps what Apple heard
        log.warning("farol ear: %s", e)
        return ""


def warm():
    """Loads the model ahead (a silent half second), so the first sentence of a call does not pay for it."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(bytes(16000))
    _ONE.submit(lambda: _write(buf.getvalue()))

"""The Cérebro's ears (24 Nov, Marco: «um WhisperFlow lá, mas tudo de graça»): what was said into the microphone, as text.
Runs as its own process (`python -m app.cerebro_ouvir <file>`), prints one JSON line {text, lang, dur}. Local and free:
faster-whisper with the same `small` model the Memecoins' Leitor already downloaded (~/.team-agent/memes/whisper); PyAV
decodes the browser's webm/opus or mp4, no ffmpeg needed.
"""
import json
import os
import sys

from .memes_ouvir import MODEL, ROOT

# words the team says that Whisper would otherwise spell wrong
HINT = "Cérebro, AMG, Claude, ChatGPT, Higgsfield, Canva, Kovel, Marco, David, widget, Hub, reel, Etsy, memecoins, FundedNext."


def _model():
    from faster_whisper import WhisperModel
    threads = int(os.environ.get("CEREBRO_THREADS") or min(8, os.cpu_count() or 4))
    return WhisperModel(os.environ.get("CEREBRO_WHISPER", MODEL), device="cpu", compute_type="int8", download_root=str(ROOT), cpu_threads=threads)


def _one(m, path: str) -> str:
    # 20 dez: a língua fixa (pt, como o ouvido do Mac) poupa uma passagem inteira do modelo: ~6 s → ~3 s neste PC.
    # CEREBRO_LANG=auto volta a adivinhar a língua; ru/en/... fixa outra.
    lang = (os.environ.get("CEREBRO_LANG") or "pt").strip().lower()
    segs, info = m.transcribe(path, vad_filter=True, beam_size=1, initial_prompt=HINT, language=None if lang == "auto" else lang)
    text = " ".join(s.text.strip() for s in segs)
    return json.dumps({"text": text.strip(), "lang": info.language, "dur": round(info.duration, 1)})   # ASCII: o stdout do Windows (cp1252) partia em «á» (20 dez)


def main(path: str):
    print(_one(_model(), path))


def serve():
    """20 dez, David: «porque pensa tão devagar»: o modelo carregava a cada frase (~12 s). Aqui fica carregado: uma linha
    com o caminho do áudio entra no stdin, uma linha JSON sai no stdout; «ready» quando o modelo está pronto."""
    m = _model()
    print("ready", flush=True)
    for line in sys.stdin:
        path = line.strip()
        if not path:
            continue
        try:
            out = _one(m, path)
        except Exception as e:   # um áudio estragado não mata o ouvido
            out = json.dumps({"error": str(e)[:200]})
        print(out, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        serve()
    else:
        main(sys.argv[1])

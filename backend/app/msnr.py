"""MSNR mentor for Copy Trading (#/copy): the knowledge base on how 044 and Billy trade (msnr-research/kb) and the
morning read «by 044 / by Billy / general» that the Claude of this PC writes from it plus their fresh posts.
Sync file work only; the one Claude call is awaited by the router. Lives on David's PC (MSNR_DIR), elsewhere it says so."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("MSNR_DIR") or Path.home() / "msnr-research")
KB = ROOT / "kb"
OUT = ROOT / "brief" / "hub_mentor.json"
ORDER = ["README.md", "00_msnr_osnovy.md", "01_044_logika.md", "02_billy_logika.md", "03_opciony_gex.md", "04_krylyuk_xau.md", "05_cot.md", "06_statistika_zhurnal.md", "07_makro_forex.md", "08_indeksy_ger40_sp500.md", "09_strimy.md"]

SYSTEM = """Ты — ментор Давида по MSNR и опционам. Он учится и сам решает, открывать ли позицию: ты не говоришь «входи», ты даёшь
уровни, сценарии, условия и объясняешь. Пиши по-русски, коротко, Markdown (заголовки ##, списки, таблицы). Опирайся ТОЛЬКО на базу знаний
и свежие посты, которые тебе даны; если данных нет — так и скажи. Цены давай по фьючерсу GC и у брокера (XAUUSD ≈ GC − спред; спред укажи)."""

ASK = """Сегодня {today}. Сделай утренний разбор по золоту (и серебру/DAX, если Billy о них пишет).

Формат:
## Коротко
2–3 строки: общий фон и главное ожидание дня.
## По логике 044
storyline 1D/4H/1H, ключевые свежие уровни (A/V, SBR/RBS, FVG 4H/1D, опционные/круглые отметки), что он сам написал (если писал),
тайминги (Азия +2 ч, открытие НЙ), сценарий «если цена придёт к X и даст реакцию — …», инвалидация.
## По логике Billy
фон (COT/ETF/ФРС/новости), опционные стены (Put/Call Wall, 0DTE), 4H POI + M15 инверсия, ADR; что он сам писал.
## Общая логика
где они сходятся / расходятся; таблица уровней: Уровень GC | у брокера | что это | чего ждать.
## Не забудь
3–5 напоминаний из базы, подходящих к сегодняшнему дню (день недели, новости, правила стопа и т.п.).
## Термин дня
один термин из сегодняшних постов с объяснением на сегодняшних ценах.

=== БАЗА ЗНАНИЙ ===
{kb}

=== СВЕЖИЕ ПОСТЫ 044 И BILLY (Telegram + Discord VART) ===
{fresh}

=== ЦЕНЫ СЕЙЧАС (из Copy Trading) ===
{price}"""


def kb() -> list[dict]:
    """The KB files in reading order, each {file, title, md}."""
    if not KB.is_dir():
        return []
    names = [n for n in ORDER if (KB / n).exists()] + sorted(p.name for p in KB.glob("*.md") if p.name not in ORDER)
    out = []
    for n in names:
        md = (KB / n).read_text("utf-8")
        title = next((l.lstrip("# ").strip() for l in md.splitlines() if l.startswith("#")), n)
        out.append({"file": n, "title": title, "md": md})
    return out


def last() -> dict | None:
    try:
        return json.loads(OUT.read_text("utf-8"))
    except (OSError, ValueError):
        return None


HOUR = int(os.environ.get("MSNR_HOUR", "7"))   # the morning read by itself, this PC's clock


def morning_cmd(hours: int = 48) -> list[str]:
    return [sys.executable, str(ROOT / "tools" / "morning.py"), str(hours)]


def fresh() -> str:
    f = ROOT / "brief" / "latest.md"
    return f.read_text("utf-8") if f.exists() else "(свежих постов нет)"


def collect(hours: int = 48) -> str:
    """Runs tools/morning.py (Telegram pages + Discord desktop) and returns brief/latest.md."""
    if (ROOT / "tools" / "morning.py").exists():
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        subprocess.run(morning_cmd(hours), cwd=ROOT / "tools", env=env, capture_output=True, timeout=600)
    return fresh()


def due() -> bool:
    """Once a day from HOUR on, only on the PC that has the KB."""
    if not KB.is_dir() or time.localtime().tm_hour < HOUR:
        return False
    return not str((last() or {}).get("at", "")).startswith(time.strftime("%Y-%m-%d"))


def _base() -> str:
    return "\n\n".join(f"--- {k['file']} ---\n{k['md']}" for k in kb() if k["file"] != "README.md")


ASK_Q = """Вопрос Давида: {q}

Ответь как ментор: коротко, по-русски, с примером на текущих уровнях, если к месту. Если это термин — объясни его и как его
использует 044 / Billy. Если он описывает график или ситуацию — разложи её по логике 044, Billy и общей. Не говори «входи».

=== БАЗА ЗНАНИЙ ===
{kb}

=== ПОСЛЕДНИЙ УТРЕННИЙ РАЗБОР ===
{brief}

=== СВЕЖИЕ ПОСТЫ ===
{fresh}

=== ЦЕНЫ СЕЙЧАС ===
{price}"""


MODE = {"short": "Режим КРАТКО: до 6–8 строк, только суть и уровни, без воды.",
        "full": "Режим ПОЛНОСТЬЮ: разбери подробно — по логике 044, Billy и общей, с таблицей уровней, условиями и инвалидацией."}
IMG_Q = """Давид прислал скриншот графика/разбора: {path}
Открой его инструментом Read. Сначала опиши, что на нём (инструмент, ТФ, цены, отмеченные зоны), потом разбери по логике 044, Billy и
общей и подкрепи данными: что говорят база, свежие посты и текущие цены за и против этой идеи. Ничего не выдумывай по картинке —
если чего-то не видно, скажи."""


def save_img(data_url: str) -> Path:
    """A pasted/uploaded picture (data URL) -> brief/ask_img/<time>.<ext>; the Claude reads it with Read."""
    import base64
    head, _, b64 = data_url.partition(",")
    ext = "jpg" if "jpeg" in head or "jpg" in head else "webp" if "webp" in head else "png"
    d = ROOT / "brief" / "ask_img"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{time.strftime('%Y%m%d_%H%M%S')}.{ext}"
    f.write_bytes(base64.b64decode(b64))
    return f


def ask_prompt(q: str, price: dict, mode: str = "short", img: Path | None = None) -> str:
    q = (q.strip() or "Что на этом графике и что ждать?") + "\n\n" + MODE.get(mode, MODE["short"])
    if img:
        q += "\n\n" + IMG_Q.format(path=img)
    return ASK_Q.format(q=q[:2500], kb=_base(), brief=(last() or {}).get("md", "(нет)")[:12000],
                        fresh=fresh()[-20000:], price=json.dumps(price or {}, ensure_ascii=False))


def qa() -> list[dict]:
    try:
        return json.loads((ROOT / "brief" / "hub_qa.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []


def remember_qa(q: str, a: str) -> list[dict]:
    out = ([{"q": q.strip(), "a": a.strip(), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}] + qa())[:30]
    f = ROOT / "brief" / "hub_qa.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    return out


def prompt(price: dict, collected: bool = False) -> str:
    base = _base()
    fresh_txt = (fresh() if collected else collect())[-40000:]
    return ASK.format(today=time.strftime("%A %d.%m.%Y %H:%M"), kb=base, fresh=fresh_txt,
                      price=json.dumps(price or {}, ensure_ascii=False))


def keep(md: str, cost: float) -> dict:
    b = {"md": md.strip(), "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "cost": round(cost or 0, 4)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(b, ensure_ascii=False), "utf-8")
    return b

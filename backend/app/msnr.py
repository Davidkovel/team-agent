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
ORDER = ["README.md", "00_msnr_osnovy.md", "01_044_logika.md", "02_billy_logika.md", "03_opciony_gex.md"]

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


def collect(hours: int = 48) -> str:
    """Runs tools/morning.py (Telegram pages + Discord desktop) and returns brief/latest.md."""
    tool = ROOT / "tools" / "morning.py"
    if tool.exists():
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        subprocess.run([sys.executable, str(tool), str(hours)], cwd=tool.parent, env=env, capture_output=True, timeout=600)
    f = ROOT / "brief" / "latest.md"
    return f.read_text("utf-8") if f.exists() else "(свежих постов нет)"


def prompt(price: dict) -> str:
    base = "\n\n".join(f"--- {k['file']} ---\n{k['md']}" for k in kb() if k["file"] != "README.md")
    fresh = collect()[-40000:]
    return ASK.format(today=time.strftime("%A %d.%m.%Y %H:%M"), kb=base, fresh=fresh,
                      price=json.dumps(price or {}, ensure_ascii=False))


def keep(md: str, cost: float) -> dict:
    b = {"md": md.strip(), "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "cost": round(cost or 0, 4)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(b, ensure_ascii=False), "utf-8")
    return b

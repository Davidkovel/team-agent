"""Importador de leitura do 044: o arquivo público t.me/s/<canal>, sem login, sem modelo, sem listener.

- Lê para trás com ?before=<id> até ao início do canal (ou até --desde).
- Deduplica por canal/ID, guarda a hora original (UTC, como o Telegram a dá) e uma versão nova só quando o texto,
  as imagens ou a marca «edited» mudam (as edições anteriores à primeira leitura não são observáveis).
- IDs em falta na sequência ficam registados: mensagem apagada, de serviço ou nunca pública.
- O texto das publicações é dado. Nunca se executa nada do que lá está escrito.

Uso:  python3 importer.py livetrading044 traderO44 [--saida ~/.team-agent/estudo044]
O arquivo fica fora do git (texto e imagens são do autor).
"""
import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = "Mozilla/5.0 (Macintosh) AMG-estudo-leitura"
BLOCK = re.compile(r'<div class="tgme_widget_message_wrap.*?(?=<div class="tgme_widget_message_wrap|<div class="tgme_widget_messages_helper|\Z)', re.S)


def fetch(channel, before=None):
    url = f"https://t.me/s/{channel}" + (f"?before={before}" if before else "")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def text_of(fragment):
    fragment = re.sub(r"<br\s*/?>", "\n", fragment)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    return html.unescape(fragment).strip()


def parse(page, channel):
    out = []
    for b in BLOCK.findall(page):
        m = re.search(r'data-post="([^/"]+)/(\d+)"', b)
        if not m or m.group(1).casefold() != channel.casefold():
            continue
        when = re.search(r'<time datetime="([^"]+)"', b)
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b, re.S)
        photos = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", b)
        links = sorted(set(re.findall(r'href="(https?://(?:www\.)?tradingview\.com/[^"]+)"', b)))
        reply = re.search(r'tgme_widget_message_reply[^>]*href="https://t\.me/[^/]+/(\d+)"', b)
        out.append({
            "channel": channel, "id": int(m.group(2)), "url": f"https://t.me/{channel}/{m.group(2)}",
            "at_utc": when.group(1) if when else None,
            "text": text_of(body.group(1)) if body else "",
            "photos": photos, "video": "tgme_widget_message_video" in b or "message_roundvideo" in b,
            "tradingview": links, "reply_to": int(reply.group(1)) if reply else None,
            "edited": bool(re.search(r'tgme_widget_message_meta[^>]*>\s*edited', b) or ">edited<" in b),
            "forwarded": "tgme_widget_message_forwarded_from" in b,
        })
    return out


def digest(row):
    return hashlib.sha256(json.dumps([row["text"], len(row["photos"]), row["edited"]], ensure_ascii=False).encode()).hexdigest()[:16]


def run(channel, outdir, since=None, pause=1.5):
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"{channel}.jsonl"
    known = {}
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            known[r["id"]] = r["sha"]
    seen, before, new = {}, None, 0
    while True:
        rows = parse(fetch(channel, before), channel)
        if not rows:
            break
        for r in rows:
            seen[r["id"]] = r
        low = min(r["id"] for r in rows)
        if before is not None and low >= before:
            break
        if since and min(r["at_utc"] or "9" for r in rows) < since:
            break
        before = low
        if low <= 1:
            break
        time.sleep(pause)
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with path.open("a") as f:
        for i in sorted(seen):
            r = seen[i]
            r["sha"] = digest(r)
            if known.get(i) != r["sha"]:
                r["version_seen_at_utc"] = stamp
                r["version"] = "first" if i not in known else "changed"
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                new += 1
    ids = sorted(seen)
    missing = [i for i in range(ids[0], ids[-1] + 1) if i not in seen] if ids else []
    meta = {"channel": channel, "read_at_utc": stamp, "first_id": ids[0] if ids else None, "last_id": ids[-1] if ids else None,
            "visible": len(ids), "missing_ids": missing, "new_or_changed_versions": new,
            "first_at_utc": seen[ids[0]]["at_utc"] if ids else None, "last_at_utc": seen[ids[-1]]["at_utc"] if ids else None}
    (outdir / f"{channel}.meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def latest(outdir, channel):
    """Última versão de cada mensagem."""
    rows = {}
    for line in (Path(outdir) / f"{channel}.jsonl").read_text().splitlines():
        r = json.loads(line)
        rows[r["id"]] = r
    return [rows[i] for i in sorted(rows)]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("channels", nargs="+")
    ap.add_argument("--saida", default=str(Path.home() / ".team-agent" / "estudo044"))
    ap.add_argument("--desde", help="ISO UTC: parar depois de passar esta data")
    a = ap.parse_args()
    for c in a.channels:
        print(json.dumps(run(c, Path(a.saida).expanduser(), a.desde), ensure_ascii=False))
    sys.exit(0)

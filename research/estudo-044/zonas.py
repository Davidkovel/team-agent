"""Hipótese do Claude (NÃO é uma regra nem um resultado do 044): nos planos com zona e alvo escritos antes do movimento,
o preço tocou a zona depois da publicação e chegou ao alvo antes de voltar a sair da zona contra?

Sem stop publicado não há R nem resultado líquido: isto é descritivo. Regras fixas, escolhidas antes de correr:
- Preço: GC=F do Yahoo, velas de 5 min (contrato contínuo da frente; uma rolagem de contrato muda o preço ~20–30 $).
- Só velas que abrem depois da hora da publicação. Zona tocada = a vela cruza a borda mais próxima da zona, em 24 h.
- Depois do toque: alvo (o mais perto, se houver dois) até 72 h; «contra máx.» = a maior distância contra além da borda
  oposta da zona, até ao alvo ou ao fim do prazo. Alvo e extremo contra na mesma vela = «ambíguo».
"""
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PLANOS = [  # id, hora UTC, lado, zona (baixo, cima), alvo
    (184, "2026-11-18T22:43:00", "short", (3745, 3750), 3700),
    (201, "2026-11-23T09:09:00", "short", (3680, 3700), 3500),
    (229, "2026-11-27T12:17:00", "long", (3650, 3685), 3725),
    (245, "2026-12-01T22:37:00", "short", (3645, 3660), 3610),
    (256, "2026-12-03T00:30:00", "long", (3645, 3650), 3710),
]


def bars():
    url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=5m&range=60d"
    d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30))
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    return [(t, o, h, l, c) for t, o, h, l, c in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"]) if None not in (o, h, l, c)]


def study(b, pid, at, side, zone, target):
    t0 = datetime.fromisoformat(at).replace(tzinfo=timezone.utc).timestamp()
    after = [x for x in b if x[0] >= t0]
    if not after:
        return {"id": pid, "estado": "sem_dados"}
    lo, hi = zone
    edge, far = (hi, lo) if side == "long" else (lo, hi)   # long: entra ao descer à zona; short: ao subir
    price0 = after[0][1]
    touch = next((x for x in after if x[0] < t0 + 86400 and (x[3] <= hi if side == "long" else x[2] >= lo)), None)
    row = {"id": pid, "lado": side, "zona": zone, "alvo": target, "preco_na_publicacao": round(price0, 1),
           "primeira_vela_utc": datetime.fromtimestamp(after[0][0], timezone.utc).strftime("%Y-%m-%d %H:%M")}
    if (side == "long" and price0 <= hi) or (side == "short" and price0 >= lo):
        row["nota"] = "preço já estava na zona ou além dela na publicação"
    if not touch:
        return {**row, "estado": "zona_nao_tocada_24h"}
    worst, hit, amb = 0.0, None, False
    for x in [y for y in after if touch[0] <= y[0] < touch[0] + 3 * 86400]:
        against = (far - x[3]) if side == "long" else (x[2] - far)
        got = x[2] >= target if side == "long" else x[3] <= target
        if got and against > worst and x[0] != touch[0]:
            amb = True
        worst = max(worst, against)
        if got:
            hit = x
            break
    iso = lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")
    return {**row, "estado": "ambiguo" if amb else ("alvo_tocado" if hit else "alvo_nao_tocado_72h"),
            "zona_tocada_utc": iso(touch[0]), "alvo_tocado_utc": iso(hit[0]) if hit else None,
            "contra_max_alem_da_zona_usd": round(max(worst, 0), 1)}


if __name__ == "__main__":
    b = bars()
    out = [study(b, *p) for p in PLANOS]
    (Path(__file__).parent / "zonas.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for o in out:
        print(o)

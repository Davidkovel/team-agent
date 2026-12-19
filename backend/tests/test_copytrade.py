"""Copy Trading (app/copytrade.py): the quick read, the Telegram page, the Claude's answer and the paper book."""
import os
import tempfile
from datetime import datetime, timezone

os.environ.setdefault("COPYTRADE_DIR", tempfile.mkdtemp())

from app.copytrade import Desk, follow, num, parse_reader, parse_tg, quick, stats  # noqa: E402

T0 = datetime(2026, 11, 24, 13, 30, tzinfo=timezone.utc).timestamp()


def bars(rows, start=T0 - 3600):
    """(o, h, l, c) rows every 5 minutes from `start`."""
    return [(start + 300 * i, o, h, lo, c, 0) for i, (o, h, lo, c) in enumerate(rows)]


def test_num():
    assert num("3,613.6") == 3613.6
    assert num("3 613,6") == 3613.6
    assert num("3,500") == 3500
    assert num("3613.6") == 3613.6


def test_quick_trade_and_prices():
    q = quick("Логика позиции:\n\n🔴 SL: 3,613.6\n⚫ Entry: 3,603.2\n🟢 TP: 3,500")
    assert q["tipo"] == "trade" and q["lado"] == "venda"
    assert (q["entrada"], q["stop"], q["alvos"]) == (3603.2, 3613.6, [3500.0])
    q = quick("Первая зона турбулентности 3,650. Если пройдем её, то забираем 3,700.")
    assert "tipo" not in q and q["precos"] == [3650.0, 3700.0]


def test_parse_tg():
    page = ('<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="livetrading044/215">'
            '<div class="tgme_widget_message_text js-message_text" dir="auto">Первая фиксация на 17 RR<br/>'
            '<a href="https://www.tradingview.com/x/aPcThdhq/">https://www.tradingview.com/x/aPcThdhq/</a></div>'
            '<time datetime="2026-11-24T16:25:00+00:00" class="time">16:25</time></div></div>')
    p = parse_tg(page, "livetrading044")[0]
    assert p["id"] == 215 and p["tv"] == ["aPcThdhq"] and "17 RR" in p["text"]
    assert p["at"] == "2026-11-24T16:25:00+00:00"


def test_reader_answer():
    got = parse_reader('blá {"posts": [{"key": "tg:x:1", "tipo": "trade", "lado": "venda", "entrada": "3641.6", '
                       '"stop": 3645.8, "alvos": [3500.1], "niveis": [], "gestao": {"acao": "inventada"}, "resumo": "ok"}]}')
    r = got["tg:x:1"]
    assert r["entrada"] == 3641.6 and r["alvos"] == [3500.1] and r["gestao"] is None


def test_follow_posted_after_entry_hits_target():
    # entered at 12:55 (the entry touched before the post), posted 13:30, target hit later
    rows = [(3630, 3632, 3629, 3631)] * 6 + [(3640, 3645.8, 3638, 3641)] + [(3636, 3638, 3630, 3632)] * 5 + \
           [(3632, 3633, 3600, 3601), (3601, 3602, 3499, 3500)]
    tr = {"at": "2026-11-24T13:30:00+00:00", "lado": "venda", "entrada": 3641.6, "stop": 3645.8, "alvos": [3500.1], "mgmt": []}
    out = follow(tr, bars(rows), T0 + 86400)
    assert out["status"] == "alvo" and out["filled_at"] == T0 - 3600 + 6 * 300
    assert abs(out["r"] - (3641.6 - 3500.1) / 4.2) < 0.01


def test_follow_partial_then_stop_at_entry():
    rows = [(3641, 3642, 3640, 3641.5)] + [(3640, 3641, 3620, 3621)] * 3 + [(3621, 3650, 3620, 3649)]
    tr = {"at": "2026-11-24T12:30:00+00:00", "lado": "venda", "entrada": 3641.6, "stop": 3645.8, "alvos": [3500],
          "mgmt": [{"at": "2026-11-24T12:45:00+00:00", "acao": "parcial", "preco": 3621.0, "pct": 50},
                   {"at": "2026-11-24T12:45:00+00:00", "acao": "stop_entrada"}]}
    out = follow(tr, bars(rows), T0)
    assert out["status"] == "entrada"
    assert abs(out["r"] - 0.5 * (3641.6 - 3621) / 4.2) < 0.01


def test_stats_keep_told_apart():
    s = stats([{"at": "2026-11-20T00:00:00+00:00", "r": 2.0, "done": True, "status": "alvo"},
               {"at": "2026-11-21T00:00:00+00:00", "r": -1.0, "done": True, "status": "stop"},
               {"at": "2026-11-22T00:00:00+00:00", "r": 9.8, "done": False, "status": "dita"}])
    assert s["n"] == 2 and s["acerto"] == 50 and s["r"] == 1.0 and s["ditas"] == 1


def test_management_goes_to_open_trade_and_plan_levels():
    d = Desk()
    d.st.update(trades=[], levels=[], alerts=[], posts=[])
    d.price = {"basis": 20.0, "gc_now": 3690.0}
    post = {"key": "tg:x:1", "at": "2026-11-24T13:31:00+00:00", "old": False, "trader": "044", "text": ""}
    d.apply(post, {"tipo": "trade", "lado": "venda", "entrada": 3641.6, "stop": 3645.8, "alvos": [3500.1], "niveis": []})
    assert d.st["trades"][0]["entrada"] == 3641.6 and d.st["alerts"][-1]["kind"] == "trade"
    gest = {"key": "tg:x:2", "at": "2026-11-24T16:01:00+00:00", "old": False, "trader": "044", "text": ""}
    d.apply(gest, {"tipo": "gestao", "gestao": {"acao": "parcial", "preco": None, "pct": 50}, "niveis": []})
    assert d.st["trades"][0]["mgmt"][0]["acao"] == "parcial"
    plan = {"key": "tg:x:3", "at": "2026-12-02T10:42:00+00:00", "old": False, "trader": "044", "text": ""}
    d.apply(plan, {"tipo": "plano", "niveis": [{"preco": 3700.0, "nota": "venda se chegar"}]})
    assert d.st["levels"][0]["preco"] == 3700.0 and d.to_xau(3700.0) == 3680.0
    d.st["levels"][0]["at"] = datetime.now(timezone.utc).isoformat()
    d.price["gc_now"] = 3697.0
    d.watch_levels()
    assert d.st["alerts"][-1]["kind"] == "nivel"
    d.watch_levels()   # no second alert within 2 h
    assert sum(1 for a in d.st["alerts"] if a["kind"] == "nivel") == 1


def test_plan_copy():
    from app.copytrade import plan_copy
    tr = {"lado": "venda", "entrada": 3700.0, "stop": 3706.0, "alvos": [3650.0], "status": "aberta"}
    # basis 26 (futures over OANDA), broker 0.3 over OANDA: 3700 futures = 3674.3 at the broker
    p = plan_copy(tr, 3701.0, 26.0, 0.3)
    assert p["ok"] and p["kind"] == "market" and p["dir"] == "sell"
    assert (p["entry"], p["sl"], p["tp"]) == (3674.3, 3680.3, 3624.3)
    p = plan_copy(tr, 3690.0, 26.0, 0.3)    # 1.7 R gone: a limit back at his entry
    assert p["ok"] and p["kind"] == "limit" and "note" in p
    assert not plan_copy(tr, 3707.0, 26.0, 0.3)["ok"]   # past his stop
    pend = {**tr, "status": "pendente"}
    assert plan_copy(pend, 3695.0, 26.0, 0.0)["kind"] == "limit"   # sell entry above the price
    assert plan_copy(pend, 3703.0, 26.0, 0.0)["kind"] == "stop"    # sell entry below the price
    assert not plan_copy({**tr, "status": "alvo"}, 3690.0, 26.0, 0.0)["ok"]


def test_close_on_another_account_does_not_close_ours():
    rows = [(3641, 3642, 3640, 3641.5)] + [(3640, 3641, 3620, 3621)] * 3
    tr = {"at": "2026-11-24T12:30:00+00:00", "lado": "venda", "entrada": 3641.6, "stop": 3645.8, "alvos": [3500], "conta": "pessoal",
          "mgmt": [{"at": "2026-11-24T12:45:00+00:00", "acao": "fechar", "preco": 3621.0, "outra_conta": True, "conta": "ftmo"}]}
    out = follow(tr, bars(rows), T0)
    assert out["status"] == "aberta"


def test_cartao_do_widget_calado(monkeypatch):
    """O cartão Copy Trading do widget só aparece com o aviso ligado em #/arquivo (19 dez, David)."""
    from app import modulos
    from app.routers import copytrade as r, local
    monkeypatch.setattr(local, "local_or_team_key", lambda req: None)
    monkeypatch.setattr(r.DESK, "widget", lambda: {"ok": True})
    monkeypatch.setattr(modulos, "muted", lambda k: True)
    assert r.widget(None) == {"ok": False}
    monkeypatch.setattr(modulos, "muted", lambda k: False)
    assert r.widget(None) == {"ok": True}

"""O painel do Farol e o briefing (18 dez)."""
from app import farol as J


def test_modo_jarvis_and_the_briefing_need_no_ai():
    """18 dez: o ecrã inteiro e o bom-dia abrem logo, sem ir ao cérebro."""
    assert J.fast(J.clean("Farol, modo Farol"))["actions"] == [{"type": "hud", "on": True}]
    assert J.fast("abre o modo completo")["actions"] == [{"type": "hud", "on": True}]
    assert J.fast("mostra-me tudo")["actions"] == [{"type": "hud", "on": True}]
    assert J.fast("fecha o modo Farol")["actions"] == [{"type": "hud", "on": False}]
    assert J.fast(J.clean("Farol, bom dia"))["actions"] == [{"type": "briefing"}]
    assert J.fast("faz-me o briefing")["actions"] == [{"type": "briefing"}]
    assert J.fast("bom dia, manda mensagem ao José") is None or J.fast("bom dia, manda mensagem ao José")["actions"][0]["type"] != "briefing"


def test_the_briefing_says_only_real_numbers():
    from datetime import datetime
    from app import farol_hud as H
    agenda = [{"title": "Reunião com o Vasco", "start": "2026-12-18T10:30", "end": "2026-12-18T11:00", "all_day": False,
               "today": True, "where": ""}]
    team = [{"who": "Marco", "state": "working", "project": "", "what": ""}]
    say = H.briefing("Marco Goucha", "Agora estão 12 graus em Leiria, céu limpo.", agenda,
                     {"tasks": 5, "blocked": 1, "approvals": 2}, team,
                     [{"sym": "BTC", "price": 98250.0, "chg": 2.4, "unit": "$"}], now=datetime(2026, 12, 18, 9, 5))
    assert say.startswith("Bom dia, Marco. É sexta, 9 e 05.")
    assert "Reunião com o Vasco às 10 e 30" in say
    assert "1 janela do Claude a trabalhar, 5 tarefas abertas, 1 bloqueada, 2 aprovações à tua espera" in say
    assert "Bitcoin nos 98,2 mil dólares, a subir 2,4%" in say
    quiet = H.briefing("", "", [], {}, [], None, now=datetime(2026, 12, 18, 21, 0))
    assert quiet == "Boa noite. É sexta, 21 e 00. Não tens nada marcado para hoje."

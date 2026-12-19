"""O Farol e as sessões do Claude Code: o que se diz, onde se pode abrir, a quem se entrega um recado e quando avisa.
Sem chamar o Claude: as sessões são inventadas aqui."""
from app import farol_claude as FC


def row(state, **kw):
    return {"id": "aaaa1111", "sid": "aaaa1111-x", "name": "Corrigir o widget", "folder": "team-agent", "cwd": "/tmp",
            "kind": "background", "farol": True, "state": state, "summary": "", **kw}


def test_nothing_read_aloud_is_code():
    text = FC.clean("Feito. ```python\nx = 1\n``` Ver `/Users/eu/projeto/app/main.py` **agora**.")
    assert FC.clean("Está em widget/team_widget/ui/pet.py.") == "Está em pet.py."
    assert "x = 1" not in text and "`" not in text and "*" not in text and "/Users" not in text and "main.py" in text


def test_it_warns_once_when_a_session_ends_fails_or_asks():
    FC._seen.clear()
    assert FC.news([row("working")], now=0) == []   # the first look is never news
    assert FC.news([row("working")], now=5) == []
    assert "acabou" in FC.news([row("done", summary="Botão corrigido.")], now=10)[0]
    assert FC.news([row("done")], now=15) == []
    FC.news([row("working")], now=20)
    assert "precisa de uma resposta" in FC.news([row("question")], now=25)[0]
    assert "falhou" in FC.news([row("failed")], now=30)[0]


def test_his_own_short_turns_are_not_announced():
    FC._seen.clear()
    FC.news([row("idle", farol=False, kind="interactive")], now=0)
    FC.news([row("working", farol=False, kind="interactive")], now=5)
    assert FC.news([row("idle", farol=False, kind="interactive")], now=20) == []
    FC.news([row("working", farol=False, kind="interactive")], now=30)
    assert FC.news([row("idle", farol=False, kind="interactive")], now=300)


def test_a_permission_is_never_answered_for_him(monkeypatch):
    monkeypatch.setattr(FC, "sessions", lambda fresh=False: [row("permission")])
    monkeypatch.setattr(FC, "_run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não devia correr nada")))
    out = FC.send("aaaa1111", "sim, podes")
    assert not out["ok"] and "só tu" in out["error"]


def test_two_with_the_same_words_are_asked_which(monkeypatch):
    monkeypatch.setattr(FC, "sessions", lambda fresh=False: [row("idle"), row("idle", id="bbbb2222", sid="bbbb2222-y", name="Cores do widget")])
    out = FC.send("widget", "continua")
    assert not out["ok"] and out["which"] == ["Corrigir o widget", "Cores do widget"]


def test_only_folders_he_trusted(monkeypatch, tmp_path):
    folder = tmp_path / "team-agent"
    folder.mkdir()
    monkeypatch.setattr(FC, "trusted", lambda: [str(folder)])
    assert FC.resolve("", "corrigir o erro no widget") == (str(folder), "")
    assert FC.resolve("team-agent")[0] == str(folder)
    path, why = FC.resolve("outra-coisa", "um site novo")
    assert not path and "confiaste" in why


def test_what_cannot_be_undone_waits_for_a_yes():
    for text in ("faz push para a main", "envia o e-mail ao cliente", "apaga a pasta", "publica o site", "compra o domínio"):
        assert FC.risky(text), text
    for text in ("corrige o erro do widget", "continua", "como é que isso vai", "só lê, sem apagar nada", "corrige e não faças push"):
        assert not FC.risky(text), text


def test_the_brain_may_ask_for_a_session_or_leave_a_word():
    from app import farol as F
    out = F.parse('{"say":"","actions":[{"type":"task","title":"a","brief":"b"},{"type":"tell","session":"aa","text":"c"}]}')
    assert [a["type"] for a in out["actions"]] == ["task", "tell"]


def test_a_session_that_will_not_stop_gets_no_copy(monkeypatch):
    calls = []
    monkeypatch.setattr(FC, "sessions", lambda fresh=False: [row("done")])
    monkeypatch.setattr(FC, "_run", lambda args, **k: calls.append(args[0]))
    monkeypatch.setattr(FC, "_alive", lambda sid: True)
    monkeypatch.setattr(FC.time, "sleep", lambda s: None)
    out = FC.send("aaaa1111", "continua")
    assert not out["ok"] and calls == ["stop"]


def test_a_warning_is_one_short_sentence_without_addresses():
    assert FC.clean("A app está aberta aqui: http://localhost:8799 Carrega em Entrar.") == "A app está aberta aqui Carrega em Entrar."
    FC._seen.clear()
    row = {"sid": "w1", "name": "widget", "state": "working", "farol": True, "summary": ""}
    FC.news([row], now=1000)
    said = FC.news([{**row, "state": "done", "summary": "Já está. Depois carrega em três botões e guarda o código."}], now=1100)
    assert said == ["«widget» acabou. Já está."]

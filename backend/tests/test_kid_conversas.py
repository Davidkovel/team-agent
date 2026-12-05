import json
import sqlite3

from app import kid_conversas


def _fake(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    roll = tmp_path / "sessions" / "2026" / "12" / "05" / "rollout-x-T1.jsonl"
    roll.parent.mkdir(parents=True)
    ev = [
        {"timestamp": "2026-12-05T10:00:00Z", "type": "response_item", "payload": {"type": "message", "role": "user",
         "content": [{"type": "input_text", "text": "<environment_context>cwd</environment_context>"}]}},
        {"timestamp": "2026-12-05T10:00:01Z", "type": "response_item", "payload": {"type": "message", "role": "developer",
         "content": [{"type": "input_text", "text": "instruções de sistema"}]}},
        {"timestamp": "2026-12-05T10:00:02Z", "type": "response_item", "payload": {"type": "message", "role": "user",
         "content": [{"type": "input_text", "text": "muda o widget, chave sk-abcdefghijklmnopqrstuvwxyz"}]}},
        {"timestamp": "2026-12-05T10:00:03Z", "type": "response_item", "payload": {"type": "reasoning", "encrypted_content": "zzz"}},
        {"timestamp": "2026-12-05T10:00:04Z", "type": "response_item", "payload": {"type": "function_call", "name": "shell",
         "arguments": "{\"cmd\": \"git status\"}"}},
        {"timestamp": "2026-12-05T10:00:05Z", "type": "response_item", "payload": {"type": "message", "role": "assistant",
         "content": [{"type": "output_text", "text": "Feito."}]}},
        {"timestamp": "2026-12-05T10:00:06Z", "type": "realtime_item", "payload": {"type": "transcript_segment", "role": "user", "text": " olá "}},
    ]
    roll.write_text("\n".join(json.dumps(e) for e in ev) + "\nnão é json\n")
    con = sqlite3.connect(tmp_path / "state_5.sqlite")
    con.execute("create table threads (id, name, title, created_at, updated_at, source, cwd, archived, rollout_path, first_user_message)")
    con.execute("insert into threads values ('T1','Widget','',1796464800,1796464806,'vscode','/x',0,?,'muda')", (str(roll),))
    con.execute("insert into threads values ('G','Guardian review','',1,2,'{\"subagent\":1}','/x',0,'','')")
    con.commit()
    con.close()


def test_lista_e_conversa(tmp_path, monkeypatch):
    _fake(tmp_path, monkeypatch)
    ts = kid_conversas.threads()
    assert [t["id"] for t in ts] == ["T1"] and ts[0]["origem"] == "app"
    assert kid_conversas.threads(query="nada") == []
    c = kid_conversas.thread("T1")
    quem = [i["quem"] for i in c["itens"]]
    assert quem == ["marco", "acao", "kid", "marco (voz)"]
    txt = json.dumps(c, ensure_ascii=False)
    assert "sk-abc" not in txt and "[segredo removido]" in txt
    assert "instruções de sistema" not in txt and "zzz" not in txt and "environment_context" not in txt
    assert "Widget" in kid_conversas.resumo_arranque()


def test_sem_codex(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "nao-existe"))
    assert kid_conversas.threads() == []
    assert "nenhuma conversa" in kid_conversas.resumo_arranque()

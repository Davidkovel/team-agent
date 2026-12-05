import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import handoff, handoff_mcp


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setenv("AMG_HANDOFF_DIR", str(tmp_path / "h"))
    monkeypatch.setenv("AMG_HANDOFF_PROJECTS", "team-agent")
    return tmp_path / "h"


def as_(monkeypatch, who):
    monkeypatch.setenv("AMG_HANDOFF_AGENT", who)


def test_round_trip_kid_claude_kid(monkeypatch, place):
    as_(monkeypatch, "kid")
    t = handoff.create("Rever o patch do Cérebro", source_ref="git:amg/kid-estado-validado")
    assert t["state"] == "pedido" and t["revision"] == 1
    as_(monkeypatch, "claude")
    assert [x["task_id"] for x in handoff.tasks()] == [t["task_id"]]
    handoff.update(t["task_id"], "a_trabalhar", "A rever", 1)
    done = handoff.update(t["task_id"], "concluido", "Corrigido o filtro da revisão", 2)
    assert done["author"] == "claude" and done["requester"] == "kid"
    as_(monkeypatch, "kid")
    seen = handoff.update(t["task_id"], "revisto", "Li o resultado", 3)
    assert seen["state"] == "revisto" and len(handoff.get(t["task_id"])["history"]) == 4
    st = os.stat(place / "events.jsonl")
    assert st.st_mode & 0o777 == 0o600 and os.stat(place).st_mode & 0o777 == 0o700


def test_duplicate_event_has_no_second_effect(monkeypatch, place):
    as_(monkeypatch, "kid")
    a = handoff.create("Uma tarefa", event_id="e-1", task_id="t-1")
    b = handoff.create("Uma tarefa", event_id="e-1", task_id="t-1")
    assert b["duplicate"] and a["task_id"] == b["task_id"]
    as_(monkeypatch, "claude")
    handoff.update("t-1", "a_trabalhar", "x", 1, event_id="e-2")
    again = handoff.update("t-1", "a_trabalhar", "x", 1, event_id="e-2")
    assert again["duplicate"] and again["revision"] == 2
    assert len((place / "events.jsonl").read_text().splitlines()) == 2
    with pytest.raises(handoff.Conflict):
        handoff.update("t-1", "bloqueado", "outro", 2, event_id="e-2")


def test_stale_revision_is_a_conflict(monkeypatch):
    as_(monkeypatch, "kid")
    t = handoff.create("Conflito")
    as_(monkeypatch, "claude")
    handoff.update(t["task_id"], "a_trabalhar", "eu", 1)
    as_(monkeypatch, "kid")
    with pytest.raises(handoff.Conflict):
        handoff.update(t["task_id"], "bloqueado", "também eu", 1)
    assert handoff.get(t["task_id"])["state"] == "a_trabalhar"


def test_permissions(monkeypatch):
    monkeypatch.delenv("AMG_HANDOFF_AGENT", raising=False)
    with pytest.raises(handoff.Denied):
        handoff.tasks()
    as_(monkeypatch, "intruso")
    with pytest.raises(handoff.Denied):
        handoff.create("x")
    as_(monkeypatch, "kid")
    with pytest.raises(handoff.Denied):
        handoff.create("x", project_id="ferreira-auto")   # outro projeto: isolado
    t = handoff.create("Pedido do KID")
    as_(monkeypatch, "claude")
    with pytest.raises(handoff.Denied):
        handoff.update(t["task_id"], "revisto", "auto-aprovação", 1)
    handoff.update(t["task_id"], "concluido", "feito", 1)
    with pytest.raises(handoff.Denied):
        handoff.update(t["task_id"], "revisto", "não fui eu que pedi", 2)
    with pytest.raises(handoff.Denied):
        handoff.create("a minha password: hunter2hunter2")
    with pytest.raises(handoff.Denied):
        handoff.create("token sk-ant-abcdefghijklmnopqrstuvwxyz")


def test_project_isolation_on_read(monkeypatch):
    monkeypatch.setenv("AMG_HANDOFF_PROJECTS", "team-agent,ferreira-auto")
    as_(monkeypatch, "kid")
    handoff.create("Ferreira", project_id="ferreira-auto")
    monkeypatch.setenv("AMG_HANDOFF_PROJECTS", "team-agent")
    as_(monkeypatch, "claude")
    assert handoff.tasks() == []


def test_mcp_stdio_reconnect(monkeypatch, place):
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "AMG_HANDOFF_DIR": str(place), "PYTHONPATH": str(backend)}

    def session(who, *calls):
        msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"}]
        msgs += [{"jsonrpc": "2.0", "id": i + 1, "method": "tools/call", "params": {"name": n, "arguments": a}}
                 for i, (n, a) in enumerate(calls)]
        out = subprocess.run([sys.executable, "-m", "app.handoff_mcp"], input="\n".join(map(json.dumps, msgs)) + "\n",
                             capture_output=True, text=True, env={**env, "AMG_HANDOFF_AGENT": who}, cwd=backend, timeout=20)
        rows = [json.loads(x) for x in out.stdout.splitlines()]
        assert rows[0]["result"]["serverInfo"]["name"] == "amg-handoff"
        return [r["result"] for r in rows[1:]]

    created = json.loads(session("kid", ("handoff_create", {"summary": "Teste MCP"}))[0]["content"][0]["text"])
    # a new process = a reconnect: the state is still there
    got = session("claude", ("handoff_list", {}), ("handoff_update", {"task_id": created["task_id"], "state": "concluido",
                                                                      "summary": "ok", "expected_revision": 1}),
                  ("handoff_update", {"task_id": created["task_id"], "state": "revisto", "summary": "não posso",
                                      "expected_revision": 2}))
    assert json.loads(got[0]["content"][0]["text"])[0]["task_id"] == created["task_id"]
    assert not got[1]["isError"] and got[2]["isError"] and "denied" in got[2]["content"][0]["text"]
    assert handoff_mcp.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/list"})["result"]["tools"]

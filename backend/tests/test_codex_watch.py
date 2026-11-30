import json
import time
from app import codex_watch as watch


def event(kind, **kw):
    return json.dumps({"type": "event_msg", "timestamp": "2026-11-29T20:00:00Z", "payload": {"type": kind, **kw}}) + "\n"


def test_long_active_turn_survives_tail(tmp_path):
    p = tmp_path / 'turn.jsonl'
    p.write_text(event('task_started') + json.dumps({'type': 'response_item', 'payload': {'type': 'custom_tool_call_output', 'output': 'x' * (watch.TAIL * 2)}}) + '\n')
    assert watch._read(p)['working'] is True
    with p.open('a') as f:
        f.write(event('task_complete'))
    assert watch._read(p)['working'] is False


def test_latest_lifecycle_wins(tmp_path):
    p = tmp_path / 'turn.jsonl'
    p.write_text(event('task_started') + event('task_complete') + event('task_started'))
    assert watch._read(p)['working'] is True
    with p.open('a') as f:
        f.write(event('turn_aborted'))
    assert watch._read(p)['working'] is False


def test_quota_freshness_and_reset():
    row = {'limits_at': 10000, 'rate_limits': {'primary': {'used_percent': 47, 'window_minutes': 300, 'resets_at': 11000},
                                            'secondary': {'used_percent': 8, 'window_minutes': 10080, 'resets_at': 50000}}}
    assert watch.usage([row], now=10001)['five'] == 47
    assert watch.usage([row], now=11001)['five'] is None
    assert watch.usage([row], now=14000)['week'] is None
    assert watch.usage([], now=10001)['five'] is None


def test_analysis_is_never_shown(tmp_path):
    p = tmp_path / 'turn.jsonl'
    p.write_text(json.dumps({'type':'response_item', 'payload':{'type':'message','role':'assistant','channel':'analysis','content':[{'text':'private'}]}})+'\n')
    assert watch._read(p)['answer'] == ''


def test_actual_file_activity_orders_threads(tmp_path, monkeypatch):
    monkeypatch.setattr(watch, 'HOME', tmp_path)
    watch._paths.clear(); watch._cache.clear()
    folder = tmp_path / 'sessions/2026/11/29'; folder.mkdir(parents=True)
    (folder / 'rollout-a.jsonl').write_text(event('task_started'))
    (tmp_path / 'session_index.jsonl').write_text(json.dumps({'id':'a','thread_name':'Conversa atual','updated_at':'2020'})+'\n')
    assert watch.threads()[0]['state'] == 'working'

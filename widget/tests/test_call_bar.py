import json
import time

from team_widget.ui.call_bar import read_state


def test_a_call_is_only_one_the_app_is_still_writing(tmp_path):
    f = tmp_path / "call.json"
    assert read_state(f) == {}
    f.write_text(json.dumps({"inCall": True, "at": time.time(), "phase": "listening"}))
    assert read_state(f)["phase"] == "listening"
    f.write_text(json.dumps({"inCall": True, "at": time.time() - 60}))   # the app was closed mid-call
    assert read_state(f) == {}
    f.write_text("{")
    assert read_state(f) == {}

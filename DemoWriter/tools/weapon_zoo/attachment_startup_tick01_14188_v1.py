"""Additive first-load pause adapter for the observed current helper tick 0/1 contract.

This preserves the frozen caller's setup, three-read settle, exact marktick
acknowledgement, and no-resume/no-step behavior. It admits only a typed helper
claim of 0 or 1; the observed cursor is still independently checked and logged.
"""
from pathlib import Path
import hashlib, json, re

def _require(ok, message):
    if not ok:
        raise ValueError(message)

def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def _write(path, obj):
    with Path(path).open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(obj, indent=2, allow_nan=False) + "\n")

def pause_first_load(nc, helper, demo, sess, out, load=None):
    # The frozen caller supplies its original loader as a sixth argument. It is
    # intentionally unused here: the already-loaded helper/session stay owned.
    if load is not None:
        _require(callable(load), "Unexpected first-load helper callback")
    sess.assert_owned()
    data = sess.data
    demo = Path(demo)
    _require(data.get("demo_path") == str(demo) and data.get("demo_sha256_pin", "").upper() == _sha(demo),
             "First loaded candidate path/hash differs")
    initial = data.get("paused_after_load_demo_tick")
    _require(type(initial) is int and initial in (0, 1), "Helper did not report the admitted fresh paused tick 0 or 1")
    token = data.get("owner_token")
    _require(isinstance(token, str) and token, "Fresh owner token absent")
    commands = ["demo_timescale 1", "demo_pause"]
    reply = nc.command(commands, timeout=8)
    sess.assert_owned()
    _write(Path(out) / "first-load-pause-setup.json", {
        "commands": commands, "dispatch_count": 1, "reply": reply,
        "bounded_step_dispatches": 0, "resume_dispatches": 0, "playdemo_dispatches": 0,
    })
    settled = nc.stable_tick(3, 20)
    sess.assert_owned()
    _write(Path(out) / "first-load-startup-settled.json", {
        "helper_claimed_paused_tick": initial, "observed_stable_tick": settled,
        "startup_settle_seconds": 20, "startup_stable_reads": 3,
        "allowed_initial_cursor_range": [0, 600],
    })
    _require(type(settled) is int and 0 <= settled <= 600, "Stable initial cursor outside existing full-play early range")
    text = nc.command(["demo_marktick"], timeout=8)
    _write(Path(out) / "first-load-fresh-tick-ack.json", {
        "commands": ["demo_marktick"], "reply": text, "observed_stable_tick": settled,
    })
    sess.assert_owned()
    matches = re.findall(r"Marked tick\s+(-?\d+)\s+in '([^'\r\n]+)'", text)
    _require(len(matches) == 1 and int(matches[0][0]) == settled and Path(matches[0][1]) == demo,
             "Fresh exact candidate settled-tick acknowledgement differs")
    row = {
        "startup_setup": {"commands": commands, "reply": reply, "dispatch_count": 1},
        "actual_initial_tick": settled, "startup_stable_reads": 3,
        "startup_settle_seconds": 20, "fresh_tick_ack": text,
        "helper_claimed_paused_tick": initial, "bounded_step_dispatches": 0,
        "resume_dispatches": 0, "playdemo_dispatches": 0,
        "measurement_exact_brackets_begin_at_anchor": 7750,
        "startup_tick_admission": "typed helper claim 0 or 1; stable cursor and exact fresh path/tick acknowledgement required",
    }
    _write(Path(out) / "startup-pause-acknowledgement.json", row)
    return row

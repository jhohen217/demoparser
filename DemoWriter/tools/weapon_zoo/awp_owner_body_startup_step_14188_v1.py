"""Bounded startup-step adapter for the owned 14188 AWP body diagnostic.

The helper's initial tick claim is only a prompt to inspect the already-loaded
session. The adapter rechecks the exact demo path/hash, performs one bounded
step with a unique echo in the same command batch, and records the observed
cursor. It never toggles pause, resumes, reloads, or assumes the step advances
by a particular number of public ticks.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest().upper()


def _write_new(path: Path, value: dict) -> None:
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(value, indent=2, allow_nan=False) + '\n')


def _exact_cursor(nc, tick: int) -> dict:
    first = nc.stable_tick(3, 8)
    second = nc.stable_tick(3, 8)
    _require(type(first) is int and type(second) is int and first == second == tick,
             'Fresh startup cursor bracket differs')
    return {'stable_reads': [first, second], 'tick': tick}


def pause_first_load(nc, helper, demo, sess, out, load=None):
    """Perform one bounded startup step and prove the resulting actual cursor."""
    if load is not None:
        _require(callable(load), 'Unexpected first-load helper callback')
    sess.assert_owned()
    demo = Path(demo)
    data = sess.data
    _require(data.get('demo_path') == str(demo)
             and type(data.get('demo_sha256_pin')) is str
             and data['demo_sha256_pin'].upper() == _sha(demo),
             'First loaded candidate path/hash differs')
    claimed = data.get('paused_after_load_demo_tick')
    _require(type(claimed) is int and claimed in (0, 1),
             'Helper initial cursor claim is not the admitted typed 0/1')
    token = data.get('owner_token')
    _require(type(token) is str and token, 'Fresh owner token absent')

    # The initial loader may still be progressing. Bind the live session to the
    # exact candidate with a read-only acknowledgement before issuing a step;
    # do not require that moving cursor to match the launch-time claim.
    sess.assert_owned()
    load_ack = nc.command(['demo_marktick'], timeout=8)
    _require(type(load_ack) is str, 'Initial exact-candidate acknowledgement is non-text')
    sess.assert_owned()
    load_matches = re.findall(r"Marked tick\s+(-?\d+)\s+in '([^'\r\n]+)'", load_ack)
    _require(len(load_matches) == 1 and Path(load_matches[0][1]) == demo
             and 0 <= int(load_matches[0][0]) <= 600,
             'Initial acknowledgement does not identify the exact candidate in the bounded startup range')
    claimed_observation = int(load_matches[0][0])

    marker = 'AWP_OWNER_STARTUP_STEP_' + hashlib.sha256(
        (token + '\n' + str(demo)).encode('utf-8')
    ).hexdigest()[:24]
    commands = ['demo_step_tick 1', 'echo ' + marker]
    sess.assert_owned()
    first_reply = nc.command(commands, timeout=8)
    _require(type(first_reply) is str, 'Startup step returned a non-text reply')
    sess.assert_owned()
    drain_reply = ''
    if first_reply.count(marker) == 0:
        drain_reply = nc.drain(2.0)
        _require(type(drain_reply) is str, 'Startup step receive-only drain returned non-text')
        sess.assert_owned()
    marker_count = (first_reply + drain_reply).count(marker)
    _require(marker_count == 1, 'Fresh startup-step echo acknowledgement absent or duplicated')
    _write_new(Path(out) / 'first-load-startup-step-acknowledgement.json', {
        'commands': commands, 'initial_reply': first_reply,
        'drain_reply': drain_reply, 'fresh_marker': marker,
        'fresh_marker_count': marker_count, 'bounded_step_dispatches': 1,
        'demo_pause_dispatches': 0, 'resume_dispatches': 0,
        'playdemo_dispatches': 0,
        'scope': 'one bounded startup step; actual public cursor is measured, not predicted',
    })

    settled = nc.stable_tick(3, 20)
    sess.assert_owned()
    _require(type(settled) is int and 0 <= settled <= 600,
             'Stable startup cursor is outside the existing 0..600 early range')
    initial = _exact_cursor(nc, settled)
    sess.assert_owned()
    mark_reply = nc.command(['demo_marktick'], timeout=8)
    _require(type(mark_reply) is str, 'Fresh startup marktick returned a non-text reply')
    sess.assert_owned()
    matches = re.findall(r"Marked tick\s+(-?\d+)\s+in '([^'\r\n]+)'", mark_reply)
    _require(len(matches) == 1 and int(matches[0][0]) == settled
             and Path(matches[0][1]) == demo,
             'Fresh exact candidate settled-tick acknowledgement differs')
    confirmed = _exact_cursor(nc, settled)
    sess.assert_owned()
    row = {
        'schema': 'awp-owner-body-bounded-startup-step.14188.v1',
        'startup_bounded_step_applied': True,
        'startup_bounded_step': {
            'commands': commands, 'initial_reply': first_reply,
            'drain_reply': drain_reply, 'fresh_marker': marker,
            'fresh_marker_count': marker_count, 'bounded_step_dispatches': 1,
            'demo_pause_dispatches': 0, 'resume_dispatches': 0,
            'playdemo_dispatches': 0,
        },
        'helper_claimed_paused_tick': claimed,
        'pre_step_candidate_ack': load_ack,
        'pre_step_observed_tick': claimed_observation,
        'actual_initial_tick': settled,
        'stable_initial_cursor': initial,
        'stable_cursor_after_fresh_ack': confirmed,
        'fresh_tick_ack': mark_reply,
        'startup_settle_seconds': 20, 'startup_stable_reads': 3,
        'resume_dispatches': 0, 'playdemo_dispatches': 0,
        'allowed_startup_cursor_range': [0, 600],
        'public_tick_delta_assumed': False,
        'native_acceptance': False,
    }
    _write_new(Path(out) / 'startup-pause-acknowledgement.json', row)
    return row

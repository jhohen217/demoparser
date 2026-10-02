"""Strict parser for owned-passive-helper snapshot progress plus one JSON object."""
from __future__ import annotations
import json, re
from datetime import datetime

PREFIX = re.compile(r'^(\S+) paused snapshot demo_tick=(\d+) server_tick=(\d+) capture=(\d+) samples=(\d+) handles=(\d+)$')

def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result

def _reject_constant(value):
    raise ValueError(f'non-finite JSON constant: {value}')

def parse_snapshot_stdout(stdout: str, expected_tick: int, expected_handle: int) -> dict:
    if type(stdout) is not str or type(expected_tick) is not int or type(expected_handle) is not int:
        raise ValueError('snapshot stdout and expected integer identity required')
    first, sep, body = stdout.partition('\n')
    if not sep:
        raise ValueError('snapshot progress prefix or JSON body missing')
    match = PREFIX.fullmatch(first.rstrip('\r'))
    if not match:
        raise ValueError('snapshot progress line does not match the pinned helper protocol')
    try:
        timestamp = datetime.fromisoformat(match.group(1))
    except ValueError as exc:
        raise ValueError('snapshot progress timestamp is invalid') from exc
    if timestamp.tzinfo is None:
        raise ValueError('snapshot progress timestamp must carry a timezone')
    prefix = tuple(int(match.group(i)) for i in range(2, 7))
    # Permit only no suffix or the one line terminator used by the helper.
    if body.endswith('\r\n'):
        body = body[:-2]
    elif body.endswith('\n'):
        body = body[:-1]
    if not body.startswith('{') or body.endswith(('\n', '\r')):
        raise ValueError('snapshot JSON object has blank or non-object framing')
    decoder = json.JSONDecoder(object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    summary, end = decoder.raw_decode(body)
    if body[end:] not in ('',):
        raise ValueError('trailing non-JSON data after snapshot object')
    if type(summary) is not dict:
        raise ValueError('snapshot body must be one JSON object')
    tick, server_tick, capture_id, samples, handles_count = prefix
    if not (0 <= tick <= 10_000_000 and 0 < server_tick <= 2**31-1 and 0 < capture_id <= 2**63-1
            and 1 <= samples <= 512 and 1 <= handles_count <= 16 and 0 <= expected_handle <= 0xFFFFFFFF):
        raise ValueError('snapshot progress values exceed the bounded helper protocol')
    int_fields=('demo_tick','demo_tick_after','native_server_tick','capture_id','samples','target_full_handle')
    if any(type(summary.get(field)) is not int for field in int_fields):
        raise ValueError('snapshot identity/counter fields must be JSON integers')
    if (tick != expected_tick or summary.get('demo_tick') != tick or summary.get('demo_tick_after') != tick
            or summary.get('native_server_tick') != server_tick
            or summary.get('capture_id') != capture_id or summary.get('samples') != samples
            or type(summary.get('handles')) is not list or len(summary['handles']) != handles_count
            or summary.get('target_full_handle') != expected_handle
            or summary.get('output_count_equals_bone_count') is not True
            or summary.get('complete') is not True):
        raise ValueError('snapshot progress prefix and JSON body disagree with requested capture')
    return summary

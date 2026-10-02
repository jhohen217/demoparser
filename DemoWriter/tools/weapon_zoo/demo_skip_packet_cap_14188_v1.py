"""Owned NetCon lease for Source 2's bounded demo skip-packet cap."""
from __future__ import annotations

import re

CAP_NAME = 'demo_max_consecutive_skip_packets'
CAP_MAX = 10000
LEASE_ATTR = '_ag2_demo_skip_packet_cap_lease_14188_v1'


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def parse_readback(reply: str) -> int:
    require(type(reply) is str, 'Skip-packet cap query returned non-text')
    rows = re.findall(r'(?im)^\s*demo_max_consecutive_skip_packets\s*=\s*"?([0-9]+)"?(?:\s|$)', reply)
    require(len(rows) == 1, 'Expected exactly one typed skip-packet cap name=value readback')
    value = int(rows[0], 10)
    require(1 <= value <= CAP_MAX, 'Skip-packet cap readback is outside the bounded integer range')
    return value


def read_skip_packet_cap(nc, assert_owned) -> tuple[int, str]:
    assert_owned()
    reply = nc.command([CAP_NAME], timeout=8)
    assert_owned()
    return parse_readback(reply), reply


def acquire_skip_packet_cap(nc, assert_owned, *, expected_original: int = 2500,
                            temporary: int = 10000) -> dict:
    require(type(expected_original) is int and 1 <= expected_original <= CAP_MAX,
            'Expected original skip cap must be a typed bounded integer')
    require(type(temporary) is int and expected_original < temporary <= CAP_MAX,
            'Temporary skip cap must be a typed bounded increase within the bound')
    require(not hasattr(nc, LEASE_ATTR), 'Skip-packet cap lease already exists on this NetCon')
    before, before_reply = read_skip_packet_cap(nc, assert_owned)
    require(before == expected_original,
            f'Skip-packet cap baseline differs: expected {expected_original}, observed {before}')
    lease = {'original': before, 'temporary': temporary, 'set_attempted': True,
             'before_reply': before_reply}
    setattr(nc, LEASE_ATTR, lease)  # install restoration evidence before mutating the cvar
    assert_owned()
    set_reply = nc.command([f'{CAP_NAME} {temporary}'], timeout=8)
    require(type(set_reply) is str, 'Skip-packet cap setter returned non-text')
    assert_owned()
    actual, actual_reply = read_skip_packet_cap(nc, assert_owned)
    require(actual == temporary, f'Skip-packet cap readback differs after set: {actual}')
    lease.update({'set_reply': set_reply, 'temporary_readback': actual_reply,
                  'temporary_readback_value': actual, 'changed': actual != before})
    return dict(lease)


def restore_skip_packet_cap(nc, assert_owned) -> dict | None:
    if not hasattr(nc, LEASE_ATTR):
        return None
    lease = getattr(nc, LEASE_ATTR)
    require(type(lease) is dict and type(lease.get('original')) is int
            and type(lease.get('temporary')) is int,
            'Skip-packet cap lease record is malformed')
    original = lease['original']
    temporary = lease['temporary']
    current, current_reply = read_skip_packet_cap(nc, assert_owned)
    if current == temporary:
        assert_owned()
        restore_reply = nc.command([f'{CAP_NAME} {original}'], timeout=8)
        require(type(restore_reply) is str, 'Skip-packet cap restore returned non-text')
        assert_owned()
        restored, restored_reply = read_skip_packet_cap(nc, assert_owned)
        require(restored == original,
                f'Skip-packet cap restoration readback differs: expected {original}, observed {restored}')
    elif current == original:
        restore_reply = None
        restored_reply = current_reply
        restored = current
    else:
        raise ValueError(f'Skip-packet cap changed outside this lease: expected {temporary} or {original}, observed {current}')
    delattr(nc, LEASE_ATTR)
    return {'schema': 'owned-demo-skip-packet-cap-lease.14188.v1',
            'original': original, 'temporary': temporary, 'observed_before_restore': current,
            'current_readback': current_reply, 'restore_reply': restore_reply,
            'restored_readback': restored_reply, 'restored_value': restored,
            'restored': restored == original}

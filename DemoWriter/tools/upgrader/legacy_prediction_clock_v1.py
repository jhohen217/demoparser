"""Normalize legacy full-command clocks for a reviewed playback trial."""

from .build_legacy_weapon_selection_diagnostic_v1 import full_command, value, wire
from .current_capture_2000938.destination_dockcase_v1 import require


HISTORY = (2, 2)
PREDICTION_OFFSET = 17
SERVER_HISTORY_FIELDS = {13, 14, 15}
UNSUPPORTED_HISTORY_FIELDS = {64, 65, 66, 67, 68, 69}


def replace_history(user, entries):
    replacements = iter(entries)
    return b''.join(
        length_field(2, next(replacements)) if (tag, kind) == HISTORY else raw
        for tag, kind, _, raw in wire.fields(user)
    )


def length_field(tag, data):
    return wire.encvar(tag << 3 | 2) + wire.encvar(len(data)) + data


def rebase_full_command(command, server_tick):
    """Return the verified one-tick rewrite, count and any protected entry index.

    Change the client clocks and unprotected render ticks, and add the
    current prediction offset. An indexed attack with server interpolation
    retains its entire entry.
    """
    user, base = full_command(command)
    client = value(command, 5, 0)
    require(type(server_tick) is int and type(client) is int and base
            and value(command, 4, 0) == server_tick
            and value(command, 6, 2) is None
            and value(base, 2, 0) == client and 2 <= server_tick - client <= 12
            and all(tag != PREDICTION_OFFSET for tag, _, _, _ in wire.fields(base)),
            'Expected full legacy command and source clocks')
    entries = [entry for tag, kind, entry, _ in wire.fields(user) if (tag, kind) == HISTORY]
    require(entries, 'Expected recorded input history')
    attacks = {value(user, tag, 0) for tag in (6, 7)} - {None, 0xffffffff, 0xffffffffffffffff}
    require(all(0 <= i < len(entries) for i in attacks), 'Attack history index is out of range')
    protected = []
    for i, entry in enumerate(entries):
        tags = {tag for tag, _, _, _ in wire.fields(entry)}
        render, player = value(entry, 4, 0), value(entry, 6, 0)
        require(type(render) is int and type(player) is int and player in (server_tick-1, server_tick)
                and 2 <= player-render <= 12 and not (tags & UNSUPPORTED_HISTORY_FIELDS),
                'Unsupported legacy history clocks or entity interpolation')
        if tags & SERVER_HISTORY_FIELDS:
            require(i in attacks and tags & SERVER_HISTORY_FIELDS == SERVER_HISTORY_FIELDS
                    and all(value(entry, tag, 2) for tag in SERVER_HISTORY_FIELDS),
                    'Incomplete or unindexed attack interpolation')
            protected.append(i)
    require(len(protected) <= 1, 'Multiple absolute attack entries need a separate clock policy')
    index = protected[0] if protected else None
    rewritten = [
        entry if i == index else wire.edit_field(entry, 4, 0, lambda _, tick=value(entry, 6, 0): tick-1)
        for i, entry in enumerate(entries)
    ]
    new_base = wire.edit_field(base, 2, 0, lambda _: server_tick-1)
    new_base += wire.encvar(PREDICTION_OFFSET << 3) + wire.encvar(256)
    new_user = wire.edit_field(replace_history(user, rewritten), 1, 2, lambda _: new_base)
    output = wire.edit_field(wire.edit_field(command, 5, 0, lambda _: server_tick-1),
                             1, 2, lambda _: new_user)

    emitted_user, emitted_base = full_command(output)
    emitted = [entry for tag, kind, entry, _ in wire.fields(emitted_user) if (tag, kind) == HISTORY]
    require(emitted == rewritten and len(emitted) == len(entries)
            and (index is None or emitted[index] == entries[index])
            and value(emitted_base, PREDICTION_OFFSET, 0) == 256, 'Rebased command did not round-trip')
    restored = [wire.edit_field(entry, 4, 0, lambda _, tick=value(old, 4, 0): tick)
                for entry, old in zip(emitted, entries, strict=True)]
    without_offset = b''.join(raw for tag, _, _, raw in wire.fields(emitted_base) if tag != PREDICTION_OFFSET)
    restored_base = wire.edit_field(without_offset, 2, 0, lambda _: client)
    restored_user = wire.edit_field(replace_history(emitted_user, restored), 1, 2, lambda _: restored_base)
    original = wire.edit_field(wire.edit_field(output, 5, 0, lambda _: client), 1, 2, lambda _: restored_user)
    require(original == command, 'Complementary command bytes changed')
    return output, len(entries) - len(protected), index

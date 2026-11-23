"""Read inspect intent from legacy full commands."""

import struct

from .build_legacy_weapon_selection_diagnostic_v1 import full_command, value, wire
from .current_capture_2000938.destination_dockcase_v1 import require


INSPECT_BUTTON = 1 << 35


def inspect_input(command):
    """Return recorded inspect masks and subticks without inferring execution."""
    _, base = full_command(command)
    require(base and value(command, 6, 2) is None, 'Expected a full legacy command')
    buttons = value(base, 3, 2)
    held, changed, scroll = (
        bool((value(buttons, tag, 0) or 0) & INSPECT_BUTTON) if buttons else False
        for tag in (1, 2, 3)
    )
    subticks = []
    for tag, kind, step, _ in wire.fields(base):
        if (tag, kind) != (18, 2) or not ((value(step, 1, 0) or 0) & INSPECT_BUTTON):
            continue
        pressed = value(step, 2, 0)
        fraction = value(step, 3, 5)
        when = None if fraction is None else struct.unpack('<f', fraction)[0]
        require(pressed in (None, 0, 1) and (when is None or 0 <= when <= 1),
                'Invalid inspect subtick state or time')
        subticks.append(dict(pressed=bool(pressed), when=when))
    if held or changed or scroll or subticks:
        return dict(held=held, changed=changed, scroll=scroll, subticks=subticks)
    return None

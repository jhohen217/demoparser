"""Require a stable explicitly paused start before the unchanged native step.

The ending target guard remains exact. Never pause late, adjust a label or
compensate by changing the native step count.
"""
import re

from .normal_step_preroll_2000947_v2 import advance_followed as step, PrerollTargetMismatch as StepTargetMismatch
from .normal_step_preroll_2000946_v2 import PrerollTargetMismatch as HostTargetMismatch
from ..current_capture_2000938 import destination_dockcase_v1 as io


def paused_start(send, read, clock, observe, *, start, mode, wire):
    first = clock()
    io.require(first['normalized_tick_readonly_candidate'] == start, 'Preroll pause barrier starts at the exact label')
    send('demo_pause')
    replies = [read(.25)]
    checks = []
    for _ in range(2):
        before = clock()
        target = observe()
        send('demo_marktick')
        reply = read(.2)
        replies.append(reply)
        labels = re.findall(r'Marked tick (\d+) in', reply)
        after = clock()
        io.require(before['normalized_tick_readonly_candidate'] == after['normalized_tick_readonly_candidate'] == start and
            labels == [str(start)] and target['mode'] == mode and target['target_wire_handle'] == wire,
            'Explicit paused preroll start must remain at the exact source label and actor')
        checks.append(dict(before=before, after=after, console_labels=labels, observer=target))
    io.require(not any('Unknown command' in reply for reply in replies), 'Native pause barrier command refused')
    return dict(command='demo_pause', start=start, checks=checks, stable=True, late_target_pause=False)


def advance_followed(send, read, observe, clock, *, start, target, mode, wire, rate):
    barrier = paused_start(send, read, clock, observe, start=start, mode=mode, wire=wire)
    try:
        result = step(send, read, observe, clock, start=start, target=target, mode=mode, wire=wire, rate=rate)
    except StepTargetMismatch as error:
        # The shared host's bounded seek-reacquisition loop catches its original
        # exception type. Preserve the complete witness and exact target guard.
        raise HostTargetMismatch(error.witness) from error
    return dict(result, producer=io.pin(__file__), native_step_producer=io.pin(step.__code__.co_filename),
                paused_start_barrier=barrier)

"""Dispatch due console inputs before ending a bounded observation phase.

Diagnostic reads may cross a deadline. Preserve actual send lateness and refuse
large overruns; command execution ticks still come only from the source DEM.
"""
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io


def run_phase(observer, send, read, snapshot, local, window, refusals,
              phase, duration, steps, previous_tick):
    started = time.monotonic()
    timing = dict(phase=phase, duration_seconds=duration,
                  maximum_overrun_seconds=.25, completed=False)
    window.setdefault('phase_timing', []).append(timing)
    at = 0
    try:
        while True:
            elapsed = time.monotonic() - started
            timing['elapsed_seconds'] = elapsed
            io.require(elapsed <= duration + .25,
                       'Control phase exceeded bounded diagnostic overrun')
            # Check due inputs before the boundary, including when the last
            # diagnostic read crossed it. Never silently omit the final input.
            while at < len(steps) and steps[at]['at_seconds'] <= elapsed:
                step = steps[at]
                send(*step['commands'])
                sent = time.monotonic() - started
                window['commands'].append(dict(
                    phase=phase, requested_seconds=step['at_seconds'],
                    sent_elapsed_wall=sent, lateness_seconds=sent-step['at_seconds'],
                    sent_after_phase_boundary=sent >= duration,
                    commands=step['commands'],
                    clock_before_or_after_is_not_command_execution=True,
                    observed_clock=observer.clock()))
                at += 1
            if elapsed >= duration:
                break
            try:
                actor = snapshot(observer, local)
                tick = actor['raw_clock']['tick_candidate']
                if tick != previous_tick:
                    window['rows'].append(dict(
                        phase=phase, elapsed_wall=time.monotonic()-started,
                        client_tick_candidate=tick,
                        active_wire_handle=actor['active_weapon_wire_handle'],
                        agent_model=actor['pawn']['model_name'],
                        weapon_model=actor['weapon']['model_name'],
                        scene_origin=actor['pawn']['scene_origin']))
                    previous_tick = tick
            except (ValueError, OSError) as error:
                refusals[str(error)] += 1
            read(.002)
        io.require(at == len(steps), 'All prescribed commands must be sent')
        timing['completed'] = True
        return previous_tick
    finally:
        timing['sent_commands'] = at
        timing['prescribed_commands'] = len(steps)

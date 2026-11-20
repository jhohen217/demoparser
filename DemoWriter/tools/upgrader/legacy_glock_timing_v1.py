"""Source-qualified Glock burst inputs and looping-idle reload timing."""

import math

from .build_viewmodel_draw_timing_v1 import f32
from .gun_timing_clock_v1 import GunTimingClock, ReloadDuringReturnClock
from .source_action_timing_v1 import LinearClipTransitionClock, reload_add_ammo_time
from .source_reload_clip_selection_v1 import select_source_reload_clip
from .weapon_idle_driver_v2 import driver_profile


WEAPON = 'weapon_glock'
CLIENT = '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1'
VPK = '7DB4D2F43E24CDA87887A8ACCE37D967464C92421E15D297AA1B8C749222432C'
BURST_SPACING = .05


def supports(bank, interval):
    return interval == 1/64 and bank.vpk_ref['sha256'] == VPK and driver_profile()['client']['sha256'] == CLIENT


class GlockReloadDuringReturnClock(ReloadDuringReturnClock):
    def __init__(self, outer, inner):
        if (not isinstance(outer, LinearClipTransitionClock) or not isinstance(inner, LinearClipTransitionClock)
                or outer.complete or not outer.target_loops
                or not outer.target_duration == inner.source_duration > 0
                or outer.next_tick != inner.next_tick or inner.advance_target_on_entry):
            raise ValueError('Reload interrupts an unqualified Glock idle return')
        self.outer, self.inner = outer, inner
        self.current = outer.current


class GlockTimingClock(GunTimingClock):
    def advance(self, tick, *, action=None, ammo_after_shot=None, ammo_before_reload=None):
        nested_reload = (action == 'reload' and self.phase == 'return' and self.return_from == 'fire')
        if not nested_reload or self.terminal_error or type(tick) is not int or tick != self.next_tick:
            return super().advance(tick, action=action, ammo_after_shot=ammo_after_shot,
                                   ammo_before_reload=ammo_before_reload)
        try:
            profile = self.profile
            selected = [select_source_reload_clip(self.graph, self.clips,
                        prefix='actions/Actions/SM/Reload/SM/' + stage, ammo_before_reload=ammo_before_reload)
                        for stage in ('Reload0', 'Reload1')]
            if selected[0][0] != selected[1][0]:
                raise ValueError('Glock reload stages need distinct clip selection')
            resource, clip = selected[0]
            profile['reload'] = clip
            profile['resources']['reload'] = resource
            profile['reload_add_ammo_time'] = reload_add_ammo_time(clip)
            inner = self._transition(tick, profile['idle']['m_flDuration'], clip['m_flDuration'],
                                     profile['reload_transition_duration'], advance_entry=False)
            self.clock = GlockReloadDuringReturnClock(self.clock, inner)
            # The qualified transition uses the same reload duration as idle-to-reload.
            self.reload_end = tick + math.ceil(clip['m_flDuration'] / (self.interval * self.scale))
            self.phase = 'reload'
            return super().advance(tick)
        except (ValueError, KeyError) as error:
            self.terminal_error = str(error)
            raise


def glock_sequence_type(base):
    class GlockSequence(base):
        def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
            if weapon != WEAPON or kind != 'gun':
                return super()._new(weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle)
            root, graph, clips = self.bank.weapon(weapon)
            first = seed_start_tick if seed == 'draw_history' else tick
            if type(first) is not int or not 0 <= first <= tick or tick-first > 4096:
                raise ValueError('Bounded source draw-history start required')
            clock = GlockTimingClock(root, graph, clips, weapon, first_tick=first, interval=self.interval,
                                     action_scale=self.scale, seed='draw' if seed == 'draw_history' else seed,
                                     initial_ammo=ammo, empty_overlay_tracks=True)
            for prior in range(first, tick):
                clock.advance(prior)
            return clock

    return GlockSequence


class BurstInputs:
    """Admit later rounds from consecutive ammo edges on the same source hold."""

    def __init__(self):
        self.pending = None

    def advance(self, previous, current, *, action, phase, packet, previous_packet, server_tick, interval):
        before, active = previous['m_bBurstMode'], current['m_bBurstMode']
        if before == active is False and self.pending is None:
            return action, None
        if type(before) is not bool or type(active) is not bool:
            raise ValueError('Typed Glock mode inputs required')
        if before != active and (phase != 'idle' or action is not None or self.pending is not None):
            raise ValueError('Glock mode edge needs an uninterrupted idle phase')
        if not active:
            if self.pending is not None:
                raise ValueError('Glock mode ended before all burst rounds')
            return action, None
        if previous.get('m_bInReload') is not False or current.get('m_bInReload') is not False:
            raise ValueError('Glock burst during reload needs a native control')
        if not packet:
            if self.pending is not None:
                raise ValueError('Glock burst needs consecutive observed packets')
            return action, None
        old_ammo, ammo = previous['m_iClip1'], current['m_iClip1']
        old_time, shot_time = previous['m_fLastShotTime'], current['m_fLastShotTime']
        if action == 'fire':
            if self.pending is not None or not previous_packet or not old_ammo >= 3 or old_ammo-ammo != 1 or shot_time <= old_time:
                raise ValueError('Exact source input and first Glock ammo edge required')
            self.pending = (shot_time, 1)
            return action, None
        if action is not None or old_time != shot_time:
            raise ValueError('Unclassified Glock burst source action')
        if self.pending is None:
            if old_ammo != ammo:
                raise ValueError('Glock ammo edge needs an accepted primary event')
            return action, None
        first, ordinal = self.pending
        expected = f32(f32(first) + ordinal*BURST_SPACING)
        age = server_tick*interval - expected
        if old_ammo == ammo and age <= interval + .00001:
            return action, None
        if (not previous_packet or shot_time != first or old_ammo-ammo != 1
                or not -.00001 <= age <= interval + .00001):
            raise ValueError('Glock subshot disagrees with its source ammo edge or accepted clock')
        self.pending = (first, 2) if ordinal == 1 else None
        return 'fire', expected

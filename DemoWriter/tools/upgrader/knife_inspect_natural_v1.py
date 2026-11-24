"""Compile the stock knives' released inspect, outro, and natural idle return."""

import math

from .build_viewmodel_draw_timing_v1 import f32, fraction_time, pack_tree, sync_time
from .knife_attack_timing_v1 import idle_limit
from .knife_idle_timing_v1 import KnifeIdleClock
from .knife_inspect_clock_v1 import KnifeInspectClock, STOCK_T_KNIFE, inspect_time, timing_node
from .source_action_timing_v1 import select_action_clip


INSPECT = 1000
OUTRO = 1001
IDLE = 50
# The current stock inspect driver publishes idle with this remaining clip time.
RELEASED_INSPECT_IDLE_LEAD = f32(0.1)


class InspectIdleReturn:
    """Base clock for the shared knife idle driver after the inspect event."""

    def __init__(self, inspect, graph, clips, entry):
        self.inspect = inspect
        self.next_tick = self.completion = entry
        self.step = inspect.transition.step
        self.outgoing_duration = inspect.profile['inspect_seconds']
        _, idle = select_action_clip(graph, clips, 'actions/Idle/SM/Idle')
        sync_time(idle, 0)
        self.idle_duration = idle['m_flDuration']
        self.source_idle_limit = idle_limit(graph, idle, entry, self.step, 1)
        nodes = dict(zip(graph['m_nodePaths'], graph['m_nodes'], strict=True))
        transition = nodes['actions/Transition Conduit/Transition']
        idle_state = nodes['actions/Idle']
        if (transition['m_nTargetStateNodeIdx'] != idle_state['m_nNodeIdx']
                or transition['m_blendWeightEasing'] != 'InOutQuad'
                or transition['m_transitionOptions']['m_flags'] != 0
                or transition['m_nDurationOverrideNodeIdx'] != -1
                or transition['m_timeOffsetOverrideNodeIdx'] != -1
                or transition['m_flTimeOffset'] != 0 or transition['m_flDuration'] <= 0):
            raise ValueError('Expected the resource-defined inspect to idle transition')
        self.progress_step = f32(self.step / transition['m_flDuration'])
        self.inspect_step = f32(self.step / self.outgoing_duration)
        self.idle_step = f32(self.step / self.idle_duration)
        self.phase = 'inspect_return'
        self.idle_time = self.progress = self.blend_time = self.output_time = 0.0
        self.outgoing_time = None
        self.weapon = timing_node(fraction_time(0), fraction_time(0))
        branch = dict(key=inspect.profile['weapon_key'], node=self.weapon)
        self.root = timing_node(fraction_time(0), fraction_time(0), [branch])

    def outgoing_child(self):
        segments = self.inspect.profile['segments']
        endpoint = dict(code_u8=len(segments) - 1, fraction_u16=65535)

        def sample(time):
            return endpoint if time == 1 else inspect_time(segments, time)

        before = self.outgoing_time
        self.outgoing_time = min(1.0, f32(before + self.inspect_step))
        return dict(key=self.inspect.profile['inspect_key'],
                    node=timing_node(sample(before), sample(self.outgoing_time)))

    def advance(self, tick):
        if tick != self.next_tick:
            raise ValueError('One consecutive released inspect return update required')
        self.next_tick += 1
        if tick == self.completion:
            payload = self.inspect.advance(tick)
            self.outgoing_time = self.inspect.transition.target_time
            self.output_time = self.outgoing_time
            return payload

        previous_idle = self.idle_time
        self.idle_time = f32(previous_idle + self.idle_step)
        if self.idle_time > 1:
            self.idle_time = f32(self.idle_time - int(self.idle_time))
        self.progress = min(1.0, f32(self.progress + self.progress_step))
        if self.progress == 1:
            self.phase = 'idle'
            before, after = previous_idle, self.idle_time
            self.weapon['children'] = []
        else:
            self.weapon['children'] = [self.outgoing_child()]
            if tick == self.completion + 1:
                before, after = previous_idle, self.idle_time
            else:
                p = self.progress
                eased = f32(2 * p * p if p < 0.5 else 1 - (-2 * p + 2) ** 2 / 2)
                duration = f32(self.outgoing_duration + f32(f32(self.idle_duration - self.outgoing_duration) * eased))
                before = self.blend_time
                self.blend_time = f32(before + f32(self.step / duration))
                after = self.blend_time
        self.output_time = after
        self.weapon['a'], self.weapon['b'] = fraction_time(before), fraction_time(after)
        self.root['a'] = self.root['b'] = self.weapon['b']
        return pack_tree(self.root)


class ReleasedKnifeInspectClock:
    """Evaluate a released inspect and the subsequent idle from recorded server ticks."""

    def __init__(self, bank, *, first_tick, release_tick, interval, weapon_index, weapon=STOCK_T_KNIFE):
        self.inspect = KnifeInspectClock(bank, first_tick=first_tick, prior_phase='draw', interval=interval,
                                         weapon=weapon)
        if type(release_tick) is not int or not 1 <= release_tick - first_tick <= 16:
            raise ValueError('An early original button release is required')
        self.next_tick = first_tick
        self.interval = interval
        self.last_server_tick = None
        self.state = self.timestamp = None
        profile = self.inspect.profile
        duration = profile['inspect_seconds']
        self.outro_fraction = profile['segments'][2][0]
        self.outro_tick = None
        self.idle_tick = first_tick + math.ceil(f32(f32(duration - RELEASED_INSPECT_IDLE_LEAD) / interval)) - 1
        _, graph, clips = bank.weapon(weapon)
        base = InspectIdleReturn(self.inspect, graph, clips, self.idle_tick)
        self.idle = KnifeIdleClock(base, graph, clips, weapon_index=weapon_index, interval=interval,
                                   action_scale=1, active_state=OUTRO, attack=False)

    def advance(self, tick, *, server_tick):
        if (type(tick) is not int or tick != self.next_tick or type(server_tick) is not int or server_tick < 0
                or self.last_server_tick is not None and server_tick != self.last_server_tick + 1):
            raise ValueError('Exact consecutive original inspect and server-clock updates required')
        if tick >= self.idle_tick:
            if self.outro_tick is None:
                raise ValueError('Expected the stock outro before the natural return')
            result = self.idle.advance(tick, server_tick=server_tick)
            state = IDLE
            phase = result['phase']
            payload = result['payload']
        else:
            payload = self.inspect.advance(tick)
            # The evaluated f32 clock crosses the resource marker. Converting
            # a nominal duration directly to ticks can miss the CT crossing.
            if self.outro_tick is None and self.inspect.transition.target_time >= self.outro_fraction:
                self.outro_tick = tick
            state = INSPECT if self.outro_tick is None else OUTRO
            phase = 'inspect' if state == INSPECT else 'inspect_outro'
        if self.state != state:
            self.state = state
            self.timestamp = f32(server_tick * self.interval)
        self.next_tick += 1
        self.last_server_tick = server_tick
        return dict(tick=tick, phase=phase, payload=payload, gameplay_state=state, timestamp=self.timestamp)

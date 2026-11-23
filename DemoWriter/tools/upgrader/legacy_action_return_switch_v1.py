"""Compose owned action-return departures calibrated on CS2 2000948."""

from .build_viewmodel_draw_timing_v1 import f32, fraction_time, pack_tree
from .gun_timing_clock_v1 import GunTimingClock
from .knife_attack_timing_v1 import INTENT_STATES, KnifeAttackClock
from .legacy_glock_timing_v1 import GlockTimingClock
from .network_anim_timing_v1 import decode
from .source_action_timing_v1 import LinearClipTransitionClock, make_recipe
from .source_weapon_timing_sequence_v1 import draw_clock


KNIFE_CONTINUE = 'continue_owned_knife_attack_return'
GUN_CONTINUE = 'continue_owned_gun_action_return'
GUN_RETARGET = 'retarget_owned_gun_fire_return_to_draw'
GUN_RESTART = 'restart_owned_gun_reload_return_draw'
MODES = frozenset({KNIFE_CONTINUE, GUN_CONTINUE, GUN_RETARGET, GUN_RESTART})

# These routes match the complete native vectors and both weapon clocks. The
# economy knife controls bind the model and subclass through subclass_create.
KNIFE_TARGETS = {
    ('weapon_knife', INTENT_STATES['primary_miss']): frozenset({
        'weapon_usp_silencer', 'weapon_awp', 'weapon_ssg08'}),
    ('weapon_knife', INTENT_STATES['secondary_miss']): frozenset({
        'weapon_usp_silencer', 'weapon_smokegrenade', 'weapon_incgrenade', 'weapon_m4a1_silencer', 'weapon_mp9'}),
    ('weapon_knife_t', INTENT_STATES['secondary_miss']): frozenset({
        'weapon_ak47', 'weapon_glock', 'weapon_awp', 'weapon_hegrenade'}),
    ('weapon_bayonet', INTENT_STATES['secondary_miss']): frozenset({'weapon_ssg08', 'weapon_hegrenade'}),
    ('weapon_knife_m9_bayonet', INTENT_STATES['secondary_miss']): frozenset({'weapon_m4a1_silencer'}),
}
GUN_TARGETS = {
    ('weapon_ak47', 'reload'): frozenset({'weapon_c4', 'weapon_smokegrenade', 'weapon_knife_t', 'weapon_bayonet'}),
    ('weapon_ak47', 'fire'): frozenset({'weapon_hegrenade', 'weapon_knife_karambit', 'weapon_knife_stiletto'}),
    ('weapon_awp', 'fire'): frozenset({'weapon_knife_t'}),
    ('weapon_deagle', 'fire'): frozenset({'weapon_knife_m9_bayonet'}),
    ('weapon_glock', 'fire'): frozenset({'weapon_knife_t'}),
    ('weapon_m4a1', 'fire'): frozenset({'weapon_hegrenade'}),
    ('weapon_m4a1_silencer', 'fire'): frozenset({'weapon_knife_canis'}),
    ('weapon_mp9', 'reload'): frozenset({'weapon_knife_stiletto'}),
    ('weapon_ssg08', 'fire'): frozenset({'weapon_bayonet'}),
    ('weapon_usp_silencer', 'fire'): frozenset({'weapon_bayonet'}),
}
FIRE_RETARGETS = frozenset({('weapon_usp_silencer', 'weapon_mp9'), ('weapon_ak47', 'weapon_usp_silencer')})
BURST_RETARGET = ('weapon_glock', 'weapon_awp')


def retarget_fire_return(clock, deploy, previous):
    transition = clock.clock
    if (not isinstance(transition, LinearClipTransitionClock) or transition.complete
            or transition.source_duration <= 0
            or transition.target_loops != isinstance(clock, GlockTimingClock)):
        raise ValueError('Expected the measured live fire return')
    progress = f32(transition.progress + f32(clock.step / transition.transition_duration))
    if progress >= 1:
        return deploy.draw_delta
    duration = f32(transition.source_duration + f32(f32(
        deploy.draw['m_flDuration'] - transition.source_duration) * progress))
    return f32(f32(previous + f32(clock.step / duration)) % 1)


def action_return_sequence_type(base):
    class OwnedActionReturnSequence(base):
        completed_glock_burst = None

        def note_completed_glock_burst(self):
            if not isinstance(self.clock, GlockTimingClock) or self.clock.phase != 'fire':
                raise ValueError('Glock burst completion requires the current accepted fire clock')
            self.completed_glock_burst = (self.clock, self.clock.fire_end)

        def _outgoing(self, tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon):
            if disposition == 'owned' and self.last['gameplay_state'] == 50:
                clock, phase = self.clock, self.last['phase']
                if (phase == 'attack_return' and isinstance(clock, KnifeAttackClock)
                        and incoming_weapon in KNIFE_TARGETS.get((self.weapon, clock.state), ())):
                    return clock.advance(tick, server_tick=server_tick)['payload'], KNIFE_CONTINUE
                if phase == 'return' and isinstance(clock, GunTimingClock):
                    if incoming_weapon in GUN_TARGETS.get((self.weapon, clock.return_from), ()):
                        return clock.advance(tick)['payload'], GUN_CONTINUE
                    pair = (self.weapon, incoming_weapon)
                    restart = clock.return_from == 'reload' and pair == ('weapon_mp9', 'weapon_usp_silencer')
                    retarget = clock.return_from == 'fire' and (
                        pair in FIRE_RETARGETS or pair == BURST_RETARGET and isinstance(clock, GlockTimingClock)
                        and self.completed_glock_burst == (clock, clock.fire_end))
                    if restart or retarget:
                        deploy = draw_clock(self.bank, self.weapon, self.kind, tick=tick,
                                            interval=self.interval, action_scale=self.scale)
                        previous = self.last['current_time']
                        if retarget:
                            current = retarget_fire_return(clock, deploy, previous)
                            data = make_recipe(clock.root, clock.graph, self.weapon, previous=previous,
                                current=current, evaluated_states=[clock.profile['actions_state']],
                                empty_overlay_tracks=True)
                            return data, GUN_RETARGET
                        tree = decode(deploy.advance(tick))['root']
                        tree['children'][0]['node']['a'] = fraction_time(previous)
                        return pack_tree(tree), GUN_RESTART
            return super()._outgoing(tick, incoming_kind, disposition, server_tick, incoming_strength, incoming_weapon)

    return OwnedActionReturnSequence

"""Recognize grip convergence after a certain source-driven context switch.

The conservative v1 proof remains unchanged. If every possible current context
differs from one selected context, the modeled native primitive overwrites its
previous context and resets blend progress on that publication. After one full
incoming blend, previous context also becomes the selected context. All paths
then have identical state, including the subsequent outgoing blend.

This proves scalar-model convergence, not graph birth, source pose fidelity or
qualification of the installed production profiles.
"""
from .source_body_history_admission_v1 import HistoryAdmission as ConservativeAdmission
from .source_body_history_admission_v1 import settling_updates


class HistoryAdmission(ConservativeAdmission):
    def __init__(self, contexts, *, interval, settings, initial_context=None):
        super().__init__(contexts, interval=interval, settings=settings, initial_context=initial_context)
        self.forced_grip_updates = settling_updates(settings['transition_seconds'], interval)
        self.grip_sync = None

    def advance(self, tick, *, weapon, hand_enabled, action_active, action_ending):
        previous = set(self.contexts)
        super().advance(tick, weapon=weapon, hand_enabled=hand_enabled,
                        action_active=action_active, action_ending=action_ending)
        if len(self.contexts) == 1 and previous.isdisjoint(self.contexts):
            target, = self.contexts
            self.grip_sync = dict(start_tick=tick, published_updates=1,
                                  target=dict(category=target[0], type=target[1]),
                                  convergence_tick=None)
        elif self.grip_sync is not None:
            target = self.grip_sync['target']
            if self.contexts != {(target['category'], target['type'])}:
                self.grip_sync = None
            else:
                self.grip_sync['published_updates'] += 1
        if (self.grip_sync is not None
                and self.grip_sync['published_updates'] >= self.forced_grip_updates):
            if self.grip_sync['convergence_tick'] is None:
                self.grip_sync['convergence_tick'] = tick
            self.known_at.setdefault('grip', tick)
        return self.ready

    def receipt(self):
        result = super().receipt()
        result.update(forced_grip_required_published_updates=self.forced_grip_updates,
                      grip_synchronization_witness=None if self.grip_sync is None else {
                          **self.grip_sync, 'target': dict(self.grip_sync['target'])},
                      forced_grip_proof='A disjoint source context change resets incoming progress '
                          'and captures the old current context. Saturation replaces previous '
                          'with the selected context, synchronizing the full modeled grip state.',
                      installed_production_profile_qualified=False)
        return result

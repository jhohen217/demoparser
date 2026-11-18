"""One ordered same-pawn scalar pass, driven by source weapon action phases.

Call once per published body update; checkpoints take snapshots. The caller
selects relevant evaluated clip samplers and owns graph-allocation/death policy.
This composes task inputs and never runs a graph or borrows output scalar bytes.
"""
import copy

from .body_aim_context_sequence_v1 import BodyAimContextSequence
from .source_aim_overlay_values_v1 import AimOverlayValues
from .source_aim_values_v1 import finite

PHASES={
    'gun':frozenset(('draw','draw_return','idle','fire','reload','return')),
    'knife':frozenset(('draw','transition','idle','attack','attack_return',
                       'idle_breaker_enter','idle_breaker','idle_breaker_return')),
    'grenade':frozenset(('draw','transition','idle','charge','charge_return','ready','throw')),
    'c4':frozenset(('draw','draw_return','idle','plant','abort_return')),
}


def source_action(kind,phase,*,silent_reload=False):
    if kind not in PHASES or phase not in PHASES[kind]or type(silent_reload)is not bool:
        raise ValueError('Source-qualified weapon family/action phase required')
    if silent_reload and not(kind=='gun'and phase=='reload'):
        raise ValueError('Silent reload flavor requires an active source gun reload')
    if phase=='draw':return 'action_deploy'
    if kind=='gun'and phase=='reload':return 'action_reload_silent'if silent_reload else'action_reload'
    return ''


class SourceBodyAimValues:
    def __init__(self,contexts,event_inputs,*,pawn_wire,interval,settings,initial_context,
                 initial_hand_enabled,initial_action_active,initial_recovery_active):
        self.context=BodyAimContextSequence(contexts,pawn_wire=pawn_wire,initial_context=initial_context)
        self.interval=finite(interval,.001,.05);self.events=event_inputs
        self.overlay=AimOverlayValues(**settings,initial_context=initial_context,
            initial_hand_enabled=initial_hand_enabled,initial_action_active=initial_action_active,
            initial_recovery_active=initial_recovery_active)
        self.last=None

    def advance(self,tick,*,pawn_wire,weapon,kind,phase,samples,silent_reload=False):
        if type(tick)is not int or self.context.last_tick is not None and tick<=self.context.last_tick:
            raise ValueError('One ordered source tick per published body update required')
        if type(pawn_wire)is not int or pawn_wire!=self.context.pawn_wire:
            raise ValueError('Exact source pawn generation required')
        # Validate all external selections before mutating either state machine.
        action=source_action(kind,phase,silent_reload=silent_reload)
        flags=self.events.derive(action,samples)
        deploy_samples=[time for name,time in samples if name in self.events.deploy]
        body_deploy_completed=action=='action_deploy'and bool(deploy_samples)and all(t==65535 for t in deploy_samples)
        if body_deploy_completed:
            # A body deployment can finish before the viewmodel draw phase.
            # Do not restart the action blend after its ending event expires.
            action='';flags=self.events.derive(action,samples)
        self.context.contexts.get(weapon,previous=self.context.snapshot()['context'])
        current=self.context.advance(tick,pawn_wire=pawn_wire,weapon=weapon)
        fields=self.overlay.step(self.interval,current,
            **{k:flags[k]for k in ('hand_enabled','action_active','action_ending')})
        fields.update({'member97.raw3':current['category'],'member98.raw5':current['type']})
        self.last=dict(tick=tick,pawn_wire=pawn_wire,weapon=weapon,kind=kind,phase=phase,
                       source_action=action,fields=fields,event_inputs=flags,context=current,
                       body_deploy_completed=body_deploy_completed)
        return copy.deepcopy(self.last)

    def snapshot(self):
        return copy.deepcopy(dict(last=self.last,context=self.context.snapshot(),overlay=self.overlay.snapshot()))

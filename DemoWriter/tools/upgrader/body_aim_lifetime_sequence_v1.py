"""Bind Aim context history to a source pawn and actual graph allocation epoch.

Current native controls retain subtype across round restart and death/respawn
when the pawn/graph generation persists. Those life changes are not automatic
Aim initialization signals. A changed graph epoch is an explicit new-graph
boundary; unknown node reactivation must not be guessed from health alone.
"""
from .body_aim_context_sequence_v1 import BodyAimContextSequence


class BodyAimLifetimeSequence:
    def __init__(self,contexts,*,pawn_wire,initial_context):
        self.sequence=BodyAimContextSequence(contexts,pawn_wire=pawn_wire,initial_context=initial_context)
        self.graph_iteration=None;self.alive=None

    def advance(self,tick,*,pawn_wire,weapon,graph_iteration,alive,published_category=None):
        if type(graph_iteration)is not int or not 1<=graph_iteration<1<<31 or type(alive)is not bool:
            raise ValueError('Bound positive graph epoch and explicit source life state required')
        changed=self.graph_iteration is not None and graph_iteration!=self.graph_iteration
        if published_category is not None and(type(published_category)is not int or not 0<=published_category<8):
            raise ValueError('Bound source body category required')
        selected=weapon if alive else None
        if alive and published_category is not None:
            prior=self.sequence.contexts.cold_context()if changed else self.sequence.snapshot()['context']
            desired=prior if selected is None else self.sequence.contexts.get(selected,previous=prior)
            if desired['category']!=published_category:
                # At a recorded restart the inventory changes one body update
                # before its serialized category. Retain the body output's
                # context; never apply a blanket one-tick delay to all inputs.
                if published_category!=prior['category']:
                    raise ValueError('Source body category cannot bind current or preceding weapon context')
                selected=None
        result=self.sequence.advance(tick,pawn_wire=pawn_wire,weapon=selected,
                                     reset_aim_node=changed)
        self.graph_iteration=graph_iteration;self.alive=alive
        return result

    def snapshot(self):
        return dict(**self.sequence.snapshot(),graph_iteration=self.graph_iteration,alive=self.alive)

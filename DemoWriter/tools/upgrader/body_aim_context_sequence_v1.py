"""One continuous, exact-pawn Aim context history, independent of packet windows.

Serialization checkpoints copy the resulting state; they do not restart this
source pass. Native Aim-node initialization may reset it through an explicit
caller signal, even within an existing graph. This tracks grip context, not
action blends or persistent bone poses.
"""


def valid_context(value):
    return (type(value)is dict and type(value.get('category'))is int and 0<=value['category']<8
            and type(value.get('type'))is int and 0<=value['type']<32)


class BodyAimContextSequence:
    def __init__(self,contexts,*,pawn_wire,initial_context):
        if type(pawn_wire)is not int or not 0<pawn_wire<0xffffff or not valid_context(initial_context):
            raise ValueError('Exact pawn generation and explicit initial Aim context required')
        self.contexts=contexts;self.pawn_wire=pawn_wire
        self._state=dict(initial_context);self.last_tick=None

    def advance(self,tick,*,pawn_wire,weapon,reset_aim_node=False):
        if (type(tick)is not int or tick<1 or self.last_tick is not None and tick<=self.last_tick
            or pawn_wire!=self.pawn_wire or type(pawn_wire)is not int):
            raise ValueError('Ordered source ticks within one exact pawn generation required')
        if type(reset_aim_node)is not bool:raise ValueError('Explicit Aim-node initialization flag required')
        previous=self.contexts.cold_context()if reset_aim_node else dict(self._state)
        state=previous if weapon is None else self.contexts.get(weapon,previous=previous)
        self._state=state;self.last_tick=tick
        return dict(state)

    def snapshot(self):
        return dict(pawn_wire=self.pawn_wire,tick=self.last_tick,context=dict(self._state))

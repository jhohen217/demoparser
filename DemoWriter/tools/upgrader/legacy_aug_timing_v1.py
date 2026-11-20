"""AUG timing from observed draw, zoom and fire inputs on legacy Nuke."""

from .gun_timing_clock_v1 import GunTimingClock
from .source_action_timing_v1 import selected_clip_nodes
from .source_fire_clip_selection_v1 import select_source_fire_clip


WEAPON = 'weapon_aug'
SCOPED_SHOT_MINIMUM_AGE = 27


def shot_branches(graph, clips, ammo):
    """Resolve the installed selector at its two measured sight amounts."""
    nodes = graph['m_nodes']
    paths = graph['m_nodePaths']
    normal_nodes = list(nodes)
    scoped = []
    for state in ('ATK0', 'ATK2'):
        prefix = 'actions/Attack/SM/' + state
        selector, = (n for p, n in zip(paths, nodes) if p == prefix+'/Selector')
        iron = nodes[selector['m_conditionNodeIndices'][1]]
        type_index, amount_index = iron['m_conditionNodeIndices']
        match = nodes[type_index]
        amount = nodes[amount_index]
        if (match['m_comparison'] != 'Matches' or WEAPON not in match['m_comparisionIDs']
                or not 0 < amount['m_flComparisonValue'] <= 1):
            raise ValueError('Installed AUG iron-sight selector changed')
        # Prove the ordinary branch with the existing selector verifier.
        # This view fixes the iron-sight condition false for resolution only.
        normal_nodes[type_index] = dict(match, m_comparisionIDs=[
            value for value in match['m_comparisionIDs'] if value != WEAPON])
        option = selector['m_optionNodeIndices'][1]
        if paths[option] != prefix+'/ShootIronsight':
            raise ValueError('Installed AUG scoped shot clip changed')
        scoped.append(nodes[option])
    normal_graph = dict(graph, m_nodes=normal_nodes)
    select_source_fire_clip(normal_graph, clips, weapon=WEAPON, ammo_after_shot=ammo)
    return normal_graph, selected_clip_nodes(graph, clips, scoped)


def scope_mode(pawn, fields):
    scoped = pawn.get('m_bIsScoped')
    zoom = fields.get('m_zoomLevel')
    if type(scoped) is not bool or type(zoom) is not int or zoom != int(scoped):
        raise ValueError('Typed AUG scope and zoom fields must agree')
    return scoped


class AUGTimingClock(GunTimingClock):
    def __init__(self, root, graph, clips, *, first_tick, interval, action_scale, initial_ammo):
        self.normal_graph, self.scoped_clip = shot_branches(graph, clips, initial_ammo)
        super().__init__(root, self.normal_graph, clips, WEAPON, first_tick=first_tick, interval=interval,
                         action_scale=action_scale, seed='draw', empty_overlay_tracks=True,
                         initial_ammo=initial_ammo)
        self.graph = graph
        self.scoped = False
        self.scope_start = None

    def advance(self, tick, *, action=None, ammo_after_shot=None, ammo_before_reload=None,
                scoped=None, scope_input=False):
        if scoped is None:  # Outgoing branch evaluation retains its last observed zoom.
            scoped = self.scoped
        if type(scoped) is not bool or (scoped != self.scoped) != scope_input:
            raise ValueError('AUG scope change requires the accepted source edge')
        if scope_input:
            phase_ok = self.phase == 'idle' or self.phase == 'return' and self.return_from == 'fire'
            if not phase_ok or action is not None:
                raise ValueError('AUG scope change interrupts an unqualified phase')
            self.scoped = scoped
            self.scope_start = tick if scoped else None
        if action == 'fire':
            if type(ammo_after_shot) is not int or not 0 <= ammo_after_shot <= 29:
                raise ValueError('AUG fire requires exact source ammo')
            if scoped and (self.scope_start is None or tick - self.scope_start < SCOPED_SHOT_MINIMUM_AGE):
                raise ValueError('AUG fire precedes the measured scoped shot age')
            resource, clip = self.scoped_clip if scoped else select_source_fire_clip(
                self.normal_graph, self.clips, weapon=WEAPON, ammo_after_shot=ammo_after_shot)
            if self.phase == 'fire' and resource != self.profile['resources']['shoot']:
                raise ValueError('AUG shot branch changes during firing')
            self.profile['shoot'] = clip
            self.profile['resources']['shoot'] = resource
            self.source_ammo_required = False
        try:
            result = super().advance(tick, action=action, ammo_after_shot=ammo_after_shot,
                                     ammo_before_reload=ammo_before_reload)
        finally:
            self.source_ammo_required = True
        if scoped and result['gameplay_state'] == 100:
            result['gameplay_state'] = self.last['gameplay_state'] = 101
        return result


def aug_sequence_type(base):
    class AUGSequence(base):
        def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
            if weapon != WEAPON:
                return super()._new(weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle)
            if kind != 'gun' or seed != 'draw':
                raise ValueError('AUG requires an observed draw for its source timing')
            root, graph, clips = self.bank.weapon(weapon)
            return AUGTimingClock(root, graph, clips, first_tick=tick, interval=self.interval,
                                  action_scale=self.scale, initial_ammo=ammo)

        def advance(self, *, aug_scoped=None, aug_scope_input=False, **kwargs):
            self.aug_scoped, self.aug_scope_input = aug_scoped, aug_scope_input
            return super().advance(**kwargs)

        def _advance(self, tick, action, ammo, server_tick, weapon_handle, throw_strength):
            if self.weapon != WEAPON:
                return super()._advance(tick, action, ammo, server_tick, weapon_handle, throw_strength)
            if type(self.aug_scoped) is not bool:
                raise ValueError('AUG requires an explicit source scope state')
            return self.clock.advance(tick, action=action, ammo_after_shot=ammo if action == 'fire' else None,
                ammo_before_reload=ammo if action == 'reload' else None, scoped=self.aug_scoped,
                scope_input=self.aug_scope_input)

    return AUGSequence

"""Select the verified legacy SSG 08 graph in the continuous weapon builder."""

from .bind_legacy_ssg08_graph_2000948_v1 import load
from .compare_ssg08_graph_variants_2000948_v1 import legacy_root
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .numeric_report_io_v1 import document
from .prove_ssg08_scope_return_2000948_v1 import WEAPON, stock_root
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .ssg08_timing_clock_v1 import StockSSG08TimingClock


ROOT_GRAPH = 'animation/graphs/viewmodel/viewmodel.vnmgraph'


def hold_key(hold):
    return tuple(hold[k] for k in ('pawn_wire', 'handle', 'start', 'end'))


class LegacySSG08Bank(ResourceBank):
    def bind_ssg08(self, path, signals, source):
        ref, binding = document(path)
        proof = load(binding['graph_evidence'])
        io.require(binding['schema'] == 'legacy-ssg08-dense-graph-bindings.2000948.v1' and
                   binding['signals'] == signals and binding['source'] == source and
                   binding['branch'] == proof['legacy_branch'] and proof['exact_after_key_remap'] and
                   self.environment == proof['resource_bank']['environment'],
                   'SSG 08 bindings must cover this source and installed graph')
        self.ssg08_holds = {hold_key(row) for row in binding['bound'] if row['observations'] > 0}
        io.require(len(self.ssg08_holds) == len(binding['bound']) and self.ssg08_holds,
                   'Exact distinct legacy SSG 08 holds required')
        raw = super().get(ROOT_GRAPH)
        _, stock = stock_root(raw)
        self.ssg08_root, branch = legacy_root(raw, stock)
        io.require(branch == binding['branch'], 'Bound installed legacy SSG 08 graph changed')
        return ref

    def get(self, resource):
        if resource == ROOT_GRAPH:
            return self.ssg08_root
        return super().get(resource)

    def admits(self, hold):
        return hold_key(hold) in self.ssg08_holds


class LegacySSG08Sequence(SourceWeaponTimingSequence):
    def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
        if weapon != WEAPON:
            return super()._new(weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle)
        if kind != 'gun' or seed != 'draw':
            raise ValueError('Legacy SSG 08 requires an observed draw and bound graph')
        root, graph, clips = self.bank.weapon(weapon)
        return StockSSG08TimingClock(root, graph, clips, weapon, first_tick=tick, interval=self.interval,
            action_scale=self.scale, seed=seed, initial_ammo=ammo, empty_overlay_tracks=True)

    def advance(self, *, scope_input=False, **kwargs):
        io.require(type(scope_input) is bool, 'Explicit accepted source scope flag required')
        self.scope_input = scope_input
        return super().advance(**kwargs)

    def _advance(self, tick, action, ammo, server_tick, weapon_handle, throw_strength):
        if self.weapon != WEAPON:
            return super()._advance(tick, action, ammo, server_tick, weapon_handle, throw_strength)
        interrupted = self.scope_input and self.clock.phase == 'fire' and tick <= self.clock.fire_end
        row = self.clock.advance(tick, action=action, ammo_after_shot=ammo if action == 'fire' else None,
            ammo_before_reload=ammo if action == 'reload' else None, scope_interrupt=interrupted)
        return dict(row, ssg08_scope_interrupted=interrupted)

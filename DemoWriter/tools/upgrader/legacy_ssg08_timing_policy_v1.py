"""Select a source-bound SSG 08 graph in the continuous weapon builder."""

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
        reviewed = proof['resource_bank']
        schema = binding['schema']
        self.ssg08_stock = schema == 'stock-ssg08-dense-graph-bindings.2000948.v1'
        role = 'stock' if self.ssg08_stock else 'legacy'
        io.require(schema in ('legacy-ssg08-dense-graph-bindings.2000948.v1',
                              'stock-ssg08-dense-graph-bindings.2000948.v1') and
                   binding['signals'] == signals and binding['source'] == source and
                   binding['branch'] == proof[role + '_branch'] and proof['exact_after_key_remap'],
                   'SSG 08 bindings must cover this source and installed graph')
        if self.ssg08_stock:
            io.require(binding['stock_scope_proof'] == proof['stock_proof']
                       and binding['stock_operands']['m_MeshGroupMask'] == 1
                       and not binding['rejected'] and load(proof['stock_proof'])['passed'],
                       'Stock SSG 08 requires complete typed source and native scope evidence')
        if self.environment != reviewed['environment']:
            old = load(reviewed['manifest'])
            model = load(binding['model_evidence'])
            io.require(binding['installed_vpk'] == self.vpk_ref and
                       binding['installed_model']['sha256'] == model['payload']['sha256'] and
                       self.environment == reviewed['environment'] | {'vpk': self.vpk_ref} and
                       old['environment'] == reviewed['environment'] and old['assets'],
                       'Rebound SSG 08 graph requires the same model and exporter')
            installed = self.manifest['assets']
            io.require(all(name in installed and row['source']['sha256'] == installed[name]['source']['sha256']
                           for name, row in old['assets'].items()), 'A reviewed SSG 08 graph payload changed')
        self.ssg08_holds = {hold_key(row) for row in binding['bound'] if row['observations'] > 0}
        io.require(len(self.ssg08_holds) == len(binding['bound']) and self.ssg08_holds,
                   'Exact distinct SSG 08 holds required')
        raw = super().get(ROOT_GRAPH)
        root, branch = stock_root(raw)
        if not self.ssg08_stock:
            root, branch = legacy_root(raw, branch)
        self.ssg08_root = root
        io.require(branch == binding['branch'], 'Bound installed SSG 08 graph changed')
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
        seeds = ('draw', 'static_idle') if self.bank.ssg08_stock else ('draw',)
        if kind != 'gun' or seed not in seeds:
            raise ValueError('SSG 08 requires a qualified seed and bound graph')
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

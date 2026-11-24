"""Use installed primary knife clocks only for contexts verified in native demos."""

from .current_capture_2000938 import destination_dockcase_v1 as io
from .knife_attack_timing_v1 import attack_profile
from .numeric_report_io_v1 import document
from .prove_primary_knife_attack_2000948_v1 import ATTACKS, attack_clock, prove
from .timing_asset_binding_v1 import matches_calibration_assets


def measured_primary_attacks(paths, bank, *, asset_binding=None):
    io.require(0 < len(paths) <= 64, 'A bounded set of native primary attack proofs is required')
    refs, profiles = [], {}
    for path in paths:
        ref, evidence = document(path)
        item, intent = evidence['variant']['item'], evidence['intent']
        io.require(evidence['schema'] == 'economy-knife-primary-clock.2000948.v1'
                   and type(item) is int and intent in ATTACKS and evidence['frames_saved'] == 0
                   and matches_calibration_assets(evidence['resource_bank']['environment'], bank, asset_binding),
                   'Primary attack proof requires the current installed assets')
        reference_ref, reference = document(evidence['reference']['path'])
        io.require(reference_ref == evidence['reference'] and reference['source'] == evidence['source'],
                   'Exact native source reference required')
        client = None if asset_binding is None else asset_binding['original_client']
        actual = prove(reference, bank, item, intent, recorded_client=client)
        io.require(all(evidence[key] == value for key, value in actual.items()),
                   'Installed clock must reproduce each native primary attack')
        weapon = actual['weapon']
        root, graph, clips = bank.weapon(weapon)
        profile = attack_profile(graph, clips, attack_id=actual['attack_id'])
        for damage in {tuple(row['damage']) if row['damage'] is not None else None for row in actual['rows']}:
            key = (item, intent, damage)
            io.require(key not in profiles, 'Duplicate measured primary attack context')
            profiles[key] = (weapon, root, graph, clips, profile)
        refs.append(ref)
    return refs, profiles


def primary_sequence_type(base):
    class PrimaryAttacks(base):
        def __init__(self, *args, primary_profiles, **kwargs):
            super().__init__(*args, **kwargs)
            self.primary_profiles = primary_profiles
            self.primary_attack = None

        def _start_primary_attack(self, weapon, tick, action, handle):
            expected, root, graph, clips, profile = self.primary_profiles[self.primary_attack]
            io.require(weapon == expected and action == self.primary_attack[1],
                       'Source item and intent must match the native primary attack')
            return attack_clock(root, graph, clips, profile, weapon, start=tick, handle=handle,
                                interval=self.interval, scale=self.scale, intent=action)

        def _new(self, weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle):
            if self.primary_attack is not None and seed == 'knife_attack':
                return self._start_primary_attack(weapon, tick, action, weapon_handle)
            return super()._new(weapon, kind, tick, seed, ammo, seed_start_tick, action, weapon_handle)

        def _advance(self, tick, action, ammo, server_tick, weapon_handle, throw_strength):
            if self.primary_attack is not None and action is not None:
                self.clock = self._start_primary_attack(self.weapon, tick, action, weapon_handle)
                action = None
            return super()._advance(tick, action, ammo, server_tick, weapon_handle, throw_strength)

    return PrimaryAttacks

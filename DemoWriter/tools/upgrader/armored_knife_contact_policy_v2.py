"""Admit any knife model with a replayable native armored-contact proof."""

from .armored_knife_contact_policy_v1 import armored_sequence_type as legacy_sequence_type
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .knife_attack_timing_v1 import INTENT_STATES, attack_profile, idle_limit
from .knife_idle_timing_v1 import KnifeIdleClock
from .numeric_report_io_v1 import document
from .prove_armored_knife_contact_2000948_v1 import prove
from .timing_asset_binding_v1 import matches_calibration_assets
from .viewmodel_timing_sequence_v1 import DrawIdleClock


def measured_contacts(paths, bank, *, asset_binding=None):
    io.require(0 < len(paths) <= 64, 'A bounded set of knife contact proofs is required')
    refs, profiles = [], {}
    for path in paths:
        ref, proof = document(path)
        item = proof['variant']['item']
        io.require(proof['schema'] == 'economy-knife-armored-contact-clock.2000948.v1' and
                   type(item) is int and item not in profiles and proof['frames_saved'] == 0 and
                   matches_calibration_assets(proof['resource_bank']['environment'], bank, asset_binding) and
                   pin_demo(proof['source']['path']) == proof['source'],
                   'Distinct native contact evidence for the current assets is required')
        reference_ref, reference = document(proof['reference']['path'])
        io.require(reference_ref == proof['reference'] and reference['source'] == proof['source'] and
                   reference['schema'] == 'native-viewmodel-switch-reference.v1' and reference['interval'] == 1/64,
                   'Exact 64 Hz native contact reference required')
        capture_ref, capture = document(reference['capture']['path'])
        io.require(capture_ref == reference['capture'] and capture['recorded_demo'] == proof['source'] and
                   capture['owned_process_closed'] and capture['runtime_unchanged'] and
                   capture['frames_saved'] == capture['process_exit_code'] == 0,
                   'Closed zero-frame source recording required')
        client = None if asset_binding is None else asset_binding['original_client']
        actual = prove(reference,bank,item,recorded_client=client)
        io.require(all(proof[key] == value for key,value in actual.items()) and
                   all(row['scored'] == row['vector_matches'] == row['state_matches'] ==
                       row['timestamp_matches'] == 96 and not row['first_differences'] for row in actual['rows']),
                   'The installed compiler must reproduce each native contact proof')
        weapon = actual['weapon']
        root, graph, clips = bank.weapon(weapon)
        profile = attack_profile(graph,clips,attack_id=actual['attack_id'])
        profiles[item] = (weapon,root,graph,clips,profile)
        refs.append(ref)
    return refs, profiles


def armored_sequence_type(base):
    class ArmoredContacts(legacy_sequence_type(base)):
        def _measured_attack(self, weapon, tick, action, handle):
            measured_weapon, root, graph, clips, profile = self.armored_profiles[self.armored_contact]
            io.require(weapon == measured_weapon and action == 'secondary_hit',
                       'Exact measured secondary contact required')
            clock = DrawIdleClock(root,graph,profile['attack'],profile['idle'],profile['state'],profile['transition'],
                                  weapon,first_held_tick=tick,interval=self.interval,action_scale=self.scale)
            clock.source_idle_limit = idle_limit(graph,profile['idle'],clock.completion,self.interval,self.scale)
            return KnifeIdleClock(clock,graph,clips,weapon_index=handle&16383,interval=self.interval,
                                  action_scale=self.scale,active_state=INTENT_STATES[action],attack=True)
    return ArmoredContacts

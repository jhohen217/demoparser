import struct
import unittest
from unittest.mock import Mock, patch

from bitarray import bitarray
from replace_resource_manifest_paths import _encode_network_message
from source2_resource_id import resource_id

from . import repair_nuke_legacy_precache_v1 as stage
from .repair_nuke_legacy_precache_v1 import CASING, SCRIPT, WINDOWS, baseline_uses, packet_use, plan, wire


class LegacyPrecache(unittest.TestCase):
    def test_other_maps_keep_nuke_aliases_and_share_weapon_model_repairs(self):
        old_window, new_window = next(iter(WINDOWS.items()))
        old = 'phase2/weapons/test_ag2.vmdl'
        new = 'weapons/test.vmdl'
        game = (None, 0, {new + '_c': {}})
        archive = (None, 0, {new_window + '_c': {}})
        records = [dict(command=8, network_type=40, tick=0xffffffff, paths=[old]),
                   dict(command=15, network_type=8, tick=0, paths=[old_window])]
        self.assertEqual(stage.plan(records, {'game': game, 'map': archive}, nuke=False),
                         [(records[0], {old: new}, set())])

    def test_plan_edits_only_proven_absent_paths(self):
        old = 'phase2/weapons/models/ak47/weapon_rif_ak47_ag2.vmdl'
        new = 'weapons/models/ak47/weapon_rif_ak47.vmdl'
        available = 'models/weapons/v_shield.vmdl'
        retired = 'models/weapons/v_axe.vmdl'
        missing_counterpart = 'phase2/weapons/models/unknown_ag2.vmdl'
        window = next(iter(WINDOWS))
        signon = dict(command=8, network_type=40, tick=0xffffffff,
                      paths=[available, old, retired, missing_counterpart])
        spawn = dict(command=15, network_type=8, tick=6570, paths=[window, SCRIPT])
        archives = {'game': (None, 0, {new+'_c': {}, available+'_c': {}})}
        self.assertEqual(plan([signon, spawn], archives), [
            (signon, {old: new}, {retired}), (spawn, {window: WINDOWS[window]}, {SCRIPT}),
        ])
        with self.assertRaisesRegex(ValueError, 'must occur once'):
            plan([signon, spawn, dict(spawn, tick=9000)], archives)

    def test_packed_baseline_identity_detected_at_non_byte_alignment(self):
        target = 'models/weapons/v_axe.vmdl'
        value = bitarray('101', endian='little')
        tail = bitarray(endian='little')
        tail.frombytes(wire.encvar(resource_id(target)))
        value.extend(tail)

        def replay(_, *, observe_value, observe_update):
            observe_value(1, 'create', b'18', value.tobytes())
            observe_value(2, 'snapshot', b'18', value.tobytes())
            observe_value(3, 'update', b'18', b'\0')

        with patch('tools.upgrader.repair_nuke_legacy_precache_v1.replay', replay):
            self.assertEqual(baseline_uses(b'', {target}),
                             ({(b'18', value.tobytes(), target): {'create', 'snapshot'}}, 2, {}))

    def test_checks_window_baselines_even_when_registrations_are_current(self):
        parent = b'pinned input'
        index = {p+'_c': {} for p in WINDOWS.values()}
        candidate = Mock()
        scan = Mock(return_value=({}, 20, {}))
        with patch.multiple(stage, pin_demo=Mock(return_value={'sha256': stage.digest(parent)}),
                            read_demo=Mock(return_value=parent),
                            manifest_inventory=Mock(return_value=[dict(paths=list(WINDOWS.values()))]),
                            directory=Mock(return_value=({}, (None, 0, index))),
                            baseline_uses=scan):
            result = stage.repair_precache('source', candidate, Mock(), Mock())
        scan.assert_called_once_with(parent, WINDOWS.keys())
        candidate.hardlink_to.assert_called_once_with('source')
        self.assertEqual(result['distinct_baseline_values_checked'], 20)

    def test_particle_creation_and_entity_control_update(self):
        def demo(*messages):
            stream = messages[0].copy()
            for message in messages[1:]:
                stream.extend(message)
            stream = stream.tobytes()
            packet = b'\x1a' + wire.encvar(len(stream)) + stream
            return b'PBDEMS2\0' + bytes(8) + b'\x07\x01' + wire.encvar(len(packet)) + packet

        def create(identity):
            return _encode_network_message(145, b'\x22\x09\x09' + struct.pack('<Q', identity))

        name = 'particles/example.vpcf'
        ids = {resource_id(name): {name}}
        update = _encode_network_message(145, b'\x08\x05\x62\x00')
        self.assertEqual(packet_use(demo(create(resource_id(name)), update), {CASING}, ids), {0: 1, 5: 1})
        with self.assertRaisesRegex(ValueError, 'resolve uniquely'):
            packet_use(demo(create(resource_id(CASING))), {CASING}, ids)
        with self.assertRaisesRegex(ValueError, 'Unclassified'):
            packet_use(demo(create(resource_id(name)), _encode_network_message(145, b'\x08\x05')),
                       {CASING}, ids)
        with self.assertRaisesRegex(ValueError, 'Wrapped'):
            packet_use(demo(create(resource_id(name)), _encode_network_message(72, b'\x08\x91\x01')),
                       {CASING}, ids)

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.weapon_zoo import prepare_pawn_body_state_transfer_14188_v1 as m

ROOT = Path(__file__).resolve().parents[2]
E = ROOT / '.scratch/pawn326-body-state-transfer-cpu-v1'
ARGS = [ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem',
        ROOT / '.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem',
        ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wB/pawn326-slot-stream.json',
        E / 'donor-body-rotation.raw.txt', E / 'donor-root-offsets.raw.txt', E / 'recipient-resident.json']


class TransferTests(unittest.TestCase):
    def test_actual_baseline_packet_mapping_and_absent_restore_retained(self):
        r = m.prepare(*ARGS, E / 'donor-baseline-fields.json')
        self.assertFalse(r['schema_augmentation_required'])
        self.assertEqual(len(r['frames']), 153)
        self.assertFalse(r['executable_schedule_emitted'])
        self.assertEqual(r['missing_raw_baseline_fields'], [])
        first = r['frames'][0]['values']
        self.assertEqual(first['m_angRotation']['bits_hex'], '527c74')
        self.assertEqual(first['m_flRootBoneOffset_z']['bits_hex'], '023d')
        self.assertEqual(first['m_flRootBoneOffset_x']['origin'], 'actual_class45_baseline')
        self.assertNotEqual(r['frames'][0]['values']['m_angRotation']['bits_hex'], r['frames'][-1]['values']['m_angRotation']['bits_hex'])
        self.assertEqual([x['value'] for x in r['recipient_restore_resident'] if 'm_flRootBoneOffset_' in x['field_name']], ['<absent/default>'] * 3)

    def test_missing_baseline_does_not_invent_zero(self):
        r = m.prepare(*ARGS)
        self.assertEqual(r['missing_raw_baseline_fields'], ['m_flRootBoneOffset_x', 'm_flRootBoneOffset_y'])
        self.assertNotIn('bits_hex', r['frames'][0]['values']['m_flRootBoneOffset_x'])

    def test_foreign_serial_and_recipe_clock_refused(self):
        for key,value in [('target_serial',690), ('frames', [])]:
            with tempfile.TemporaryDirectory() as d:
                x=json.loads(ARGS[2].read_text()); x[key]=value
                p=Path(d)/'slots.json'; p.write_text(json.dumps(x)); args=list(ARGS);args[2]=p
                with self.assertRaises(ValueError): m.prepare(*args)

    def test_descriptor_mismatch_refused(self):
        original=m.descriptors
        def changed(demo, version, prefix):
            r=original(demo,version,prefix)
            if version==3:r['m_angRotation']['metadata'].append([3,0,20])
            return r
        with patch.object(m,'descriptors',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'descriptor-compatible'):m.prepare(*ARGS)

    def test_truncated_wire_bits_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'raw.txt';p.write_text('  tick 1\n    CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_angRotation VecXYZ([0,1,0]) path [9, 7] bits 23:01\n')
            with self.assertRaisesRegex(ValueError,'malformed'):m.raw_writes(p)


if __name__=='__main__':unittest.main()

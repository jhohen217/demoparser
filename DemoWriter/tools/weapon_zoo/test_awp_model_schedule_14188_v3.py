"""Focused tests for the exact per-frame AWP m_hModel identity join."""
from copy import deepcopy
import csv, json
from pathlib import Path
import unittest

from tools.weapon_zoo.audit_awp_model_schedule_14188_v3 import derive_schedule_with_model
from tools.weapon_zoo.derive_awp_sequence_age_schedule_14188_v2 import read_pack_weaponselects

ROOT=Path(r'C:\demoparser\DemoWriter')
WORK=ROOT/'.scratch'/'awp-sequence-model-v3-query-run'
OLD=ROOT/'.scratch'/'sequence-clock-derived-v1'
STREAM=json.loads((ROOT/'.scratch'/'final-graft-cumulative-v6-wb326-v10'/'wB'/'pawn326-slot-stream.json').read_text())
PACK=ROOT/'reports'/'presentation-debug-20260930'/'phase-enforcement-ab-20260930'/'nonwa-lookahead0-candidates-v1'/'wB-lookahead0-candidate.ag2p'
MODEL=8629077258365044185

def rows(path): return json.loads(Path(path).read_text())
def net(path):
    with Path(path).open(newline='',encoding='utf-8-sig') as f:
        return {int(r['demo_tick']):int(r['net_tick']) for r in csv.DictReader(f)}

def build(donor_models=None,base_models=None,target_models=None,target_records=None):
    run=rows(ROOT/'.scratch'/'wb326-inventory-v10-run-root'/'run-0d616164a9'/'result.json')
    arm=run['checks']['replay_prime']['arm_verified']; player=next(x for x in arm['players'] if x['old_pawn']=='326')
    return derive_schedule_with_model(frames=deepcopy(STREAM['frames']),
        donor_records=rows(OLD/'donor-audit.json'),base_records=rows(OLD/'base-audit.json'),
        target_records=deepcopy(rows(WORK/'final-audit.json') if target_records is None else target_records),
        donor_model_records=deepcopy(rows(WORK/'donor-audit.json') if donor_models is None else donor_models),
        base_model_records=deepcopy(rows(WORK/'base-audit.json') if base_models is None else base_models),
        target_model_records=deepcopy(rows(WORK/'final-audit.json') if target_models is None else target_models),
        donor_net=net(OLD/'donor-netticks-6988-7140.csv'),
        target_net={t:n for t,n in net(WORK/'final-netticks.csv').items() if 1549<=t<=1701},
        prime_arm_server_tick=arm['server_tick'],prime_arm_service_time=player['service_time'],
        donor_awp={'entity':493,'class_id':189,'serial':116,'entity_handle':1901037,'class_name':'CWeaponAWP',
            'owner_entity':165,'owner_class_id':45,'owner_serial':87,'owner_handle':1425573,'item_def':9,'subclass_id':2473296462},
        target_awp={'entity':574,'class_id':184,'serial':483,'entity_handle':7914046,'class_name':'CWeaponAWP',
            'owner_entity':326,'owner_class_id':41,'owner_serial':689,'owner_handle':11288902,'item_def':9,'subclass_id':2473296462},
        pack_weaponselects=read_pack_weaponselects(PACK.read_bytes(),pawn=326,first_tick=1549,last_tick=1701),
        expected_model_resource_id=MODEL,
        final_candidate_sha256='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6')

def mutate(rows_, tick, value):
    row=next(r for r in rows_ if r['tick']==tick and r['entity_id'] in (493,574) and r['field_path']==[4,16])
    row['value']=value

class ModelJoinTests(unittest.TestCase):
    def test_actual_153_frame_three_stream_join(self):
        out=build()
        self.assertEqual(out['frame_count'],153)
        self.assertEqual(out['schema'],'awp-age-preserving-derived-field-schedule.v3')
        self.assertEqual(out['model_identity']['resource_id'],MODEL)
        self.assertTrue(out['model_identity']['all_frames_match_same_current_asset_resource_id'])
        self.assertEqual(out['frames'][0]['final_candidate_awp_model_resource_id'],MODEL)
        self.assertEqual(out['frames'][-1]['donor_awp_model_resource_id'],MODEL)
        self.assertFalse(out['apply_authorized'])
        self.assertFalse(out['native_acceptance'])
        self.assertEqual(out['required_rewrite_input_sha256'],'198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6')

    def test_donor_model_change_rejected(self):
        donor=rows(WORK/'donor-audit.json'); mutate(donor,7000,'U64(8629077258365044184)')
        with self.assertRaisesRegex(ValueError,'resource ID differs'):
            build(donor_models=donor)

    def test_base_model_change_rejected(self):
        base=rows(WORK/'base-audit.json'); mutate(base,1600,'U64(1)')
        with self.assertRaisesRegex(ValueError,'resource ID differs'):
            build(base_models=base)

    def test_final_candidate_model_change_rejected(self):
        target=rows(WORK/'final-audit.json'); mutate(target,1699,'U64(8629077258365044184)')
        with self.assertRaisesRegex(ValueError,'resource ID differs'):
            build(target_models=target)

    def test_wrong_wire_type_rejected(self):
        target=rows(WORK/'final-audit.json'); mutate(target,1549,'U32(8629077258365044185)')
        with self.assertRaisesRegex(ValueError,'expected U64'):
            build(target_models=target)

    def test_duplicate_model_sample_rejected(self):
        donor=rows(WORK/'donor-audit.json'); donor.append(deepcopy(next(r for r in donor if r['tick']==6988 and r['field_path']==[4,16])))
        with self.assertRaisesRegex(ValueError,'duplicated'):
            build(donor_models=donor)

    def test_missing_model_sample_rejected(self):
        base=rows(WORK/'base-audit.json'); base=[r for r in base if not (r['tick']==1701 and r['field_path']==[4,16])]
        with self.assertRaisesRegex(ValueError,'cover the exact 153-frame'):
            build(base_models=base)

    def test_final_query_entity_identity_change_rejected(self):
        target=rows(WORK/'final-audit.json'); row=next(r for r in target if r['tick']==1549 and r['field_path']==[4,16]); row['serial']=484
        with self.assertRaisesRegex(ValueError,'entity/class/serial changed'):
            build(target_models=target)

if __name__=='__main__': unittest.main(verbosity=2)

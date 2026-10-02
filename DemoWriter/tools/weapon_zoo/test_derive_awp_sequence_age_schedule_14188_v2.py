"""Focused production-row tests for the read-only WB326 AWP schedule derivation."""
from copy import deepcopy
import csv, json
from pathlib import Path
import struct
import unittest

from tools.weapon_zoo.derive_awp_sequence_age_schedule_14188_v2 import derive_schedule, read_pack_weaponselects

ROOT=Path(r'C:\demoparser\DemoWriter')
WORK=ROOT/'.scratch'/'sequence-clock-derived-v1'
STREAM=json.loads((ROOT/'.scratch'/'final-graft-cumulative-v6-wb326-v10'/'wB'/'pawn326-slot-stream.json').read_text())
PACK=ROOT/'reports'/'presentation-debug-20260930'/'phase-enforcement-ab-20260930'/'nonwa-lookahead0-candidates-v1'/'wB-lookahead0-candidate.ag2p'

def load_rows(n): return json.loads((WORK/f'{n}-audit.json').read_text())
def load_net(p):
    with p.open(newline='',encoding='utf-8-sig') as f: return {int(r['demo_tick']):int(r['net_tick']) for r in csv.DictReader(f)}

def build(donor=None,target=None,base=None,frames=None,dnet=None,tnet=None,pack=None):
    run=json.loads((ROOT/'.scratch'/'wb326-inventory-v10-run-root'/'run-0d616164a9'/'result.json').read_text())
    arm=run['checks']['replay_prime']['arm_verified']; p=next(x for x in arm['players'] if x['old_pawn']=='326')
    return derive_schedule(frames=deepcopy(STREAM['frames'] if frames is None else frames),
        donor_records=deepcopy(load_rows('donor') if donor is None else donor),
        target_records=deepcopy(load_rows('candidate') if target is None else target),
        base_records=deepcopy(load_rows('base') if base is None else base),
        donor_net=load_net(WORK/'donor-netticks-6988-7140.csv') if dnet is None else dnet,
        target_net=load_net(ROOT/'.scratch'/'sequence-clock-audit-v1'/'source-window-netticks.csv') if tnet is None else tnet,
        prime_arm_server_tick=arm['server_tick'],prime_arm_service_time=p['service_time'],
        donor_awp={'entity':493,'class_id':189,'serial':116,'entity_handle':1901037,
            'class_name':'CWeaponAWP','owner_entity':165,'owner_class_id':45,'owner_serial':87,
            'owner_handle':1425573,'item_def':9,'subclass_id':2473296462},
        target_awp={'entity':574,'class_id':184,'serial':483,'entity_handle':7914046,
            'class_name':'CWeaponAWP','owner_entity':326,'owner_class_id':41,'owner_serial':689,
            'owner_handle':11288902,'item_def':9,'subclass_id':2473296462},
        pack_weaponselects=read_pack_weaponselects(PACK.read_bytes(),pawn=326,first_tick=1549,last_tick=1701) if pack is None else pack)

def change(records,tick,entity,path,value):
    row=next(r for r in records if r['tick']==tick and r['entity_id']==entity and r['field_path']==path)
    row['value']=value

class ScheduleTests(unittest.TestCase):
    def test_real153_frame_derivation(self):
        out=build()
        self.assertEqual(out['frame_count'],153)
        self.assertEqual(out['frames'][0]['donor_capture_demo_tick'],6988)
        self.assertEqual(out['frames'][-1]['donor_capture_demo_tick'],7140)
        self.assertEqual(out['donor_to_target_net_tick_offset'],90815)
        self.assertEqual(out['derived_sequence_values'],{'U64(1)':153})
        self.assertEqual(out['derived_start_values'],{'1783.921875':153})
        self.assertEqual(out['frames'][0]['donor_age_ticks_64hz'],1005)
        self.assertEqual(out['frames'][-1]['donor_age_ticks_64hz'],1157)
        self.assertFalse(out['apply_authorized'])
        self.assertFalse(out['native_acceptance'])

    def test_target_owner_mutation_rejected(self):
        rows=load_rows('candidate'); change(rows,1549,574,[2],'U32(11288903)')
        with self.assertRaisesRegex(ValueError,'target AWP identity/lifetime changed'):
            build(target=rows)

    def test_awp_becoming_active_is_rejected(self):
        rows=load_rows('candidate'); change(rows,1600,326,[88,1],'U32(7914046)')
        with self.assertRaisesRegex(ValueError,'AWP is active'):
            build(target=rows)

    def test_target_graft_diff_is_rejected(self):
        rows=load_rows('candidate'); change(rows,1549,574,[4,9],'U64(1)')
        with self.assertRaisesRegex(ValueError,'base-to-graft AWP fields differ'):
            build(target=rows)

    def test_broken_clock_mapping_rejected(self):
        tnet=load_net(ROOT/'.scratch'/'sequence-clock-audit-v1'/'source-window-netticks.csv')
        tnet[1600]+=1
        with self.assertRaisesRegex(ValueError,'net ticks are not consecutive'):
            build(tnet=tnet)

    def test_slotstream_gap_rejected(self):
        frames=deepcopy(STREAM['frames']); frames.pop(42)
        with self.assertRaisesRegex(ValueError,'153-frame'):
            build(frames=frames)

    def test_sequence_semantics_are_not_inferred(self):
        out=build()
        self.assertEqual(out['frames'][0]['donor_awp_sequence_wire'],'U64(1)')
        self.assertEqual(out['frames'][0]['current_target_sequence_wire'],'U64(5)')
        self.assertTrue(any('no ASEQ' in x for x in out['limits']))

    def test_actual_pack_has_no_awp_weaponselect(self):
        selected=read_pack_weaponselects(PACK.read_bytes(),pawn=326,first_tick=1549,last_tick=1701)
        self.assertEqual(len(selected),153)
        self.assertNotIn(574,selected.values())
        self.assertEqual(set(selected.values()),{915,916})

    def test_pack_awp_selection_is_rejected(self):
        payload=bytearray(PACK.read_bytes())
        magic,version,players,first,ticks=struct.unpack_from('<4sIIiI',payload,0)
        roster=[struct.unpack_from('<IIII',payload,20+i*16) for i in range(players)]
        player=next(i for i,row in enumerate(roster) if row[0]==326)
        record=20+players*16+(player*ticks+(1600-first))*328
        struct.pack_into('<i',payload,record+52,574)
        selected=read_pack_weaponselects(bytes(payload),pawn=326,first_tick=1549,last_tick=1701)
        with self.assertRaisesRegex(ValueError,'effective pack selects'):
            build(pack=selected)

if __name__=='__main__': unittest.main(verbosity=2)

"""Focused tests against the saved actual six-window mapping and event exports."""
import copy
import json
import unittest
from pathlib import Path

from tools.weapon_zoo import prepare_systemic_generated_body_mapping_14188_v1 as subject

DATA=subject.ROOT/'.scratch/systemic-generated-body-mapping-cpu-v2'

class SystemicMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proposal=json.loads((DATA/'proposal.json').read_text())
        cls.events=json.loads((DATA/'target-events.json').read_text())

    def test_actual_all_actor_continuity_and_handoffs(self):
        p=self.proposal
        self.assertEqual(len(p['mappings']),60)
        for actor in subject.PAWNS:
            maps=[m for m in p['mappings'] if m['target_entity']==actor]
            self.assertEqual([m['window'] for m in maps],subject.WINDOWS)
            self.assertEqual([q['target_tick'] for m in maps for q in m['ticks']],list(range(1549,2548)))
            self.assertEqual(len({(m['target_class'],m['target_serial']) for m in maps}),1)
        self.assertEqual(sum(len(m['ticks']) for m in p['mappings']),9990)
        self.assertEqual(sum(w['desired_field_writes'] for w in p['windows']),39960)
        self.assertEqual(p['boundary_policy']['internal_resets'],0)
        self.assertEqual(p['boundary_policy']['internal_handoffs'],5)
        self.assertFalse(p['boundary_policy']['final_restore_qualified'])
        self.assertFalse(p['DEM_written'])

    def test_actual_sixty_lifetime_joins(self):
        for m in self.proposal['mappings']:
            with self.subTest(window=m['window'],actor=m['target_entity']):
                target=subject.lifetime_at(self.events,m['target_entity'],[q['target_tick'] for q in m['ticks']])
                donor=subject.lifetime_at(json.loads((DATA/f"{m['window']}-donor-events.json").read_text()),m['donor_entity'],[q['donor_tick'] for q in m['ticks']])
                self.assertEqual(target,(m['target_class'],m['target_serial'],'CCSPlayerPawn'))
                self.assertEqual(donor,(m['donor_class'],m['donor_serial'],'CCSPlayerPawn'))

    def test_actual_exit_absence_is_not_zero_qualification(self):
        rows=self.proposal['final_exit_fields']
        self.assertEqual(len(rows),40)
        self.assertEqual(sum(r['value']=='<absent/default>' for r in rows),30)
        self.assertEqual(sum(r['field_path']==[12,7] and r['value']!='<absent/default>' for r in rows),10)
        self.assertTrue(self.proposal['donor_all_fields_present'])
        self.assertFalse(self.proposal['native_restore_scope']['qualifies_other_pawns'])
        self.assertFalse(self.proposal['native_restore_scope']['qualifies_final2548'])

    def test_gap_duplicate_and_bool_ticks_refused(self):
        m=self.proposal['mappings'][0]
        frames=[{'source_tick':q['donor_tick'],'target_tick':q['target_tick']} for q in m['ticks']]
        for field,value in [('target_tick',frames[1]['target_tick']+1),('source_tick',frames[0]['source_tick']),('source_tick',True)]:
            changed=copy.deepcopy(frames);changed[1][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                subject.validate_frames(changed,1549,1701)

    def test_actual_same_index_generation_change_refused(self):
        m=next(m for m in self.proposal['mappings'] if m['window']=='wB' and m['target_entity']==326)
        events=copy.deepcopy(self.events)
        events.append({'tick':1550,'entity':326,'kind':'delete'})
        events.append({'tick':1550,'entity':326,'kind':'create','class_id':41,'serial':m['target_serial']+1,'class_name':'CCSPlayerPawn'})
        with self.assertRaisesRegex(ValueError,'generation change'):
            subject.lifetime_at(events,326,[1549,1550,1551])

if __name__=='__main__':unittest.main()

"""CPU-only actual absence proof rejoin plus candidate parser refusals."""
import copy,csv,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import context_recipe_inputs_14188_v2 as m
import test_context_recipe_inputs_14188_v1 as old
import audit_context_pose_14188_v2 as audit

class Tests(unittest.TestCase):
    def fixture(self):
        temp,d,p,c,o,r=old.Tests().fixture();r['schema']='context-recipe-inputs.14188.v2'
        proof=json.loads(m.ABSENCE_PROOF.read_text())
        for index in (143,298):
            e=next(x for x in proof['exports'] if x['actor']==index)
            r['actors'][str(index)]['original_source']={'namespace':'absent_original_AG2','absence_proof':str(m.ABSENCE_PROOF),'absence_proof_sha256':m.ABSENCE_SHA,'csv':e['csv'],'csv_sha256':e['sha256'],'source_full_handle':32768+index}
        p.write_text(json.dumps(r));return temp,d,p,c,r
    def test_actual_original_exports_and_nonempty_candidate_are_separate(self):
        temp,d,p,c,r=self.fixture()
        try:
            report,ix,pins=m.admit(p,c,m.matcher.sha(c).upper())
            self.assertIsNone(ix[143]['original_source']);self.assertIsNone(ix[298]['original_source']);self.assertTrue(ix[143]['candidate_source_graft']);self.assertIn(str(m.ABSENCE_PROOF),pins)
            result=audit.match_bytes(b'0'*32,b'aa',0,ix[143]['original_source']);self.assertEqual(result['status'],'absent_original_AG2_namespace');self.assertEqual(result['candidate_serialized_demo_ticks'],[])
        finally:temp.cleanup()
    def test_absent_candidate_refuses(self):
        temp,d,p,c,r=self.fixture()
        try:
            r['actors']['143']['candidate_source_graft']['namespace']='absent_original_AG2';p.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError,'Candidate AG2'):m.admit(p,c,m.matcher.sha(c).upper())
        finally:temp.cleanup()
    def test_proof_csv_namespace_fullhandle_wrong_pin_refuse(self):
        for mode in ('proof','csv','namespace','serial_sentinel','wrong_index','bool_handle'):
            temp,d,p,c,r=self.fixture()
            try:
                row=r['actors']['143']['original_source']
                if mode=='proof':row['absence_proof_sha256']='0'*64
                if mode=='csv':row['csv_sha256']='0'*64
                if mode=='namespace':row['namespace']='serialized_AG2'
                if mode=='serial_sentinel':row['source_full_handle']=0xffffffff
                if mode=='wrong_index':row['source_full_handle']+=1
                if mode=='bool_handle':row['source_full_handle']=True
                p.write_text(json.dumps(r))
                with self.subTest(mode=mode),self.assertRaises(ValueError):m.admit(p,c,m.matcher.sha(c).upper())
            finally:temp.cleanup()
    def test_candidate_empty_payload_even_rehashed_manifest_refuses(self):
        temp,d,p,c,r=self.fixture()
        try:
            row=r['actors']['143']['candidate_source_graft'];cp=Path(row['csv']);cp.write_text('tick,slot,payload_len,topology_hex\n0,-1,,\n');mp=Path(row['manifest']);manifest=json.loads(mp.read_text());manifest['sources'][0]['sha256']=m.matcher.sha(cp);mp.write_text(json.dumps(manifest));row.update(csv_sha256=m.matcher.sha(cp).upper(),manifest_sha256=m.matcher.sha(mp).upper());p.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError,'CSV row'):m.admit(p,c,m.matcher.sha(c).upper())
        finally:temp.cleanup()
    def test_present_payload_slot_writes_bytecols_and_unsorted_absence_refuse(self):
        # Additive fixtures drive the actual production absence parser. Only
        # exact proof/hash constants and fake demo/writer hashing are patched;
        # no game files, sources, or retained raw exports are modified.
        for mode in ('payload','topology','slot','writes','bytes','unsorted','empty'):
            temp,d,p,c,r=self.fixture()
            try:
                original=r['actors']['143']['original_source'];proof=json.loads(m.ABSENCE_PROOF.read_text());e=next(x for x in proof['exports'] if x['actor']==143);cp=d/'bad.csv'
                fields=['tick','slot','payload_len','topology_hex','writes']+(['b0'] if mode=='bytes' else []);rows=[{'tick':0,'slot':-1,'payload_len':'','topology_hex':'','writes':0},{'tick':1,'slot':-1,'payload_len':'','topology_hex':'','writes':0}]
                if mode=='payload':rows[0]['payload_len']=32
                if mode=='topology':rows[0]['topology_hex']='aa'
                if mode=='slot':rows[0]['slot']=0
                if mode=='writes':rows[0]['writes']=1
                if mode=='unsorted':rows.reverse()
                if mode=='empty':rows=[]
                with cp.open('w',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
                e.update(csv=str(cp),sha256=m.matcher.sha(cp).upper(),bytes=cp.stat().st_size);e['argv'][-1]=str(cp);e['ag2_namespace_observation'].update(csv_rows=len(rows),tick_range=[0,1]);bp=d/'badproof.json';bp.write_text(json.dumps(proof));original.update(csv=str(cp),csv_sha256=e['sha256'],absence_proof=str(bp),absence_proof_sha256=m.matcher.sha(bp).upper())
                with self.subTest(mode=mode),patch.object(m,'ABSENCE_PROOF',bp),patch.object(m,'ABSENCE_SHA',original['absence_proof_sha256']),self.assertRaises((ValueError,KeyError)):m.absence(original,143)
            finally:temp.cleanup()

if __name__=='__main__':unittest.main(verbosity=2)

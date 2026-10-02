"""Compiled native-reset admission fixtures; no native run or DEM application.

Native receipt operands are synthetic CPU fixtures with the saved production
envelope and exact_tick dictionaries. They never qualify real default values.
The borrower and baseline/recipient wire bits use the actual sealed DEMs.
"""
import copy
import hashlib
import json
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.weapon_zoo.test_read_owned_awp_phase_operands_14188_v5 import fixture
from tools.weapon_zoo import read_owned_awp_phase_operands_14188_v5 as reader
from tools.weapon_zoo.prepare_pawn_body_state_transfer_14188_v1 import raw_writes

ROOT=Path(__file__).resolve().parents[2]
BIN=ROOT/'.scratch/current-slotpool-target/debug/graft-generated-body-state-v2.exe'
TARGET=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
DONOR=ROOT/'.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
MAPPING=ROOT/'.scratch/pawn326-body-state-transfer-cpu-v1/mapping.json'
PRIOR=ROOT/'.scratch/awp-phase-root-diagnostic-v2-root/result.json'
NATIVE_PLAN=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/awp-owner-body-restore-v7-plan.json'
TARGET_SHA='198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def save(p,v):p.write_text(json.dumps(v),encoding='utf-8');return {'path':str(p),'sha256':sha(p)}

def synthetic_closed_native_files(out,change=lambda receipt:None):
    plan=json.loads(NATIVE_PLAN.read_text(encoding='utf-8'))
    prior=json.loads(PRIOR.read_text(encoding='utf-8'))
    rows=[]
    for case in plan['cases']:
        tick=case['public_tick'];row=copy.deepcopy(prior['cases'][1]);row['case']=case
        row['owner']['demo_sha256_pin']=TARGET_SHA.lower()
        # Real V5 sampler, replacing only its memory I/O with the existing fixture.
        r,args,scene,*_=fixture();r.put(scene+320+232,struct.pack('<3f',0,0,0))
        sample=reader.sample_with_operands(*args)
        body=sample['root_scene_operands']['owner_body_operands']
        world=json.loads(Path(row['world_binding']['path']).read_text())
        pawn=next(p['pawn'] for p in world['after']['player_pawns'] if p['pawn']['handle']==row['live_actor']['full_handle'])
        for side in ('before','after'):
            body[side]['owner_full_handle']=row['live_actor']['full_handle']
            body[side]['owner_identity']['handle']=row['live_actor']['full_handle']
            body[side]['owner_identity']['entity']=pawn['entity']
            body[side]['owner_identity']['identity']=pawn['identity']
        raw=copy.deepcopy(row['words']['raw'])
        raw['schema']='owned-awp-phase-root-owner-body-operands.14188.v5'
        raw['observation']['before']=sample;raw['observation']['after']=copy.deepcopy(sample)
        raw['observation']['public_demo_tick']=None;raw['public_tick']=None
        row['words']['raw']=raw
        row['words']['public_tick_bracket']=[{'tick':tick,'stable_reads':[tick,tick]} for _ in range(2)]
        session=json.loads(Path(row['cleanup']['session_path']).read_text())
        session['demo_sha256_pin']=TARGET_SHA.lower()
        ref=save(out/f'session-{tick}.json',session)
        row['cleanup']['session_path']=ref['path'];row['cleanup']['session_sha256']=ref['sha256']
        rows.append(row)
    for row in rows:
        world=json.loads(Path(row['world_binding']['path']).read_text())
        row['_fixture_world']=world
    receipt=dict(prior,cases=rows,inputs=plan['inputs'])
    change(receipt)
    for row in rows:
        row['world_binding']=save(out/f"world-{row['case']['public_tick']}.json",row.pop('_fixture_world'))
        ref=save(out/f"raw-{row['case']['public_tick']}.json",row['words']['raw'])
        row['words'].update(ref)
    plan_path=out/'native-plan.json';save(plan_path,plan)
    receipt['plan_path']=str(plan_path);receipt['plan_sha256']=sha(plan_path)
    result_path=out/'synthetic-native-result.json';save(result_path,receipt)
    return result_path,plan_path

class NativeQualifiedBodyRestore(unittest.TestCase):
    def invoke(self,change=lambda r:None):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);result,plan=synthetic_closed_native_files(out,change)
            report=out/'prepare.json'
            run=subprocess.run([str(BIN),'prepare',str(TARGET),str(DONOR),str(MAPPING),str(result),sha(result),str(plan),sha(plan),str(report)],capture_output=True,text=True,timeout=180)
            return run,json.loads(report.read_text()) if report.exists() else None

    def test_actual_compiled_borrower_with_synthetic_native_zero_proof_has_616_exact_rows(self):
        result,report=self.invoke();self.assertEqual(result.returncode,0,result.stderr)
        self.assertFalse(report['DEM_written']);self.assertFalse(report['acceptance_passed'])
        self.assertEqual(len(report['borrowed_writes']),616)
        original=json.loads((MAPPING.parent/'compiled-preparation.json').read_text())['borrowed_writes']
        self.assertEqual(report['borrowed_writes'][:612],original)
        exits={tuple(r['field_path']):r['wire_bits'] for r in report['borrowed_writes'][612:]}
        self.assertEqual({p:v for p,v in exits.items() if p!=(12,7)},{(12,48):'1:01',(12,49):'1:01',(12,50):'1:01'})
        # Exact resident recipient1702 yaw, never a native angle re-encoding.
        resident=raw_writes(ROOT/'.scratch/pawn326-body-state-transfer-cpu-v2/recipient-restore-yaw.raw.txt')
        self.assertEqual(exits[(12,7)],next(str(f['bit_length'])+':'+f['bits_hex'] for f in resident if f['tick']==1702 and f['name']=='m_angRotation'))

    def refuse(self,change,needle):
        result,report=self.invoke(change);self.assertNotEqual(result.returncode,0);self.assertIsNone(report);self.assertIn(needle,result.stderr)

    def mutate_body(self,receipt,key,value):
        for obs_side in ('before','after'):
            for body_side in ('before','after'):
                receipt['cases'][0]['words']['raw']['observation'][obs_side]['root_scene_operands']['owner_body_operands'][body_side][key]=value

    def test_nonzero_negativezero_or_nonfinite_native_offsets_refused(self):
        for bits in ('00000000000000000000803f','000000800000000000000000','0000c07f0000000000000000'):
            with self.subTest(bits=bits):self.refuse(lambda r:self.mutate_body(r,'model_state_root_offsets_raw_hex',bits),'native')

    def test_changed_generation_or_typed_boolean_tick_refused(self):
        self.refuse(lambda r:r['cases'][0]['live_awp_identity'].update(owner_full_handle=22577478+32768),'owner/model join')
        self.refuse(lambda r:r['cases'][0]['words']['public_tick_bracket'][0].update(tick=True),'must be an integer')

    def test_coherent_same_index_wrong_generation_refused_against_recipient_lifetime(self):
        def change(receipt):
            row=receipt['cases'][0];old=row['live_actor']['full_handle'];new=old+32768
            self.assertEqual(old&32767,new&32767)
            row['live_actor']['full_handle']=new;row['live_awp_identity']['owner_full_handle']=new
            for side in ('before','after'):
                for body_side in ('before','after'):
                    b=row['words']['raw']['observation'][side]['root_scene_operands']['owner_body_operands'][body_side]
                    b['owner_full_handle']=new;b['owner_identity']['handle']=new
                for pawn in row['_fixture_world'][side]['player_pawns']:
                    if pawn['pawn']['handle']==old:pawn['pawn']['handle']=new
                for weapon in row['_fixture_world'][side]['world_weapons']:
                    if weapon['presentation']['owner_handle']==old:weapon['presentation']['owner_handle']=new
        self.refuse(change,'recipient generation differs')

    def test_wrong_candidate_wrong_rtti_and_open_cleanup_refused(self):
        self.refuse(lambda r:r['cases'][0]['case'].update(candidate_sha256='0'*64),'candidate differs')
        self.refuse(lambda r:self.mutate_body(r,'body_component_rtti',{'name':'.?AVCBodyComponentSkeletonInstance@@','object_suboffset':0}),'SAS/body identity differs')
        self.refuse(lambda r:r.update(normal_owned_cleanup=False),'closed read-only evidence')

    def test_changed_second_body_pass_and_nonfinite_angle_refused(self):
        self.refuse(lambda r:r['cases'][0]['words']['raw']['observation']['after']['root_scene_operands']['owner_body_operands']['after'].update(root_offset_reset_serial_u32=999),'engine/sample bracket differs')
        self.refuse(lambda r:self.mutate_body(r,'m_angRotation_raw_hex','0000c07f0000000000000000'),'angles nonfinite')

if __name__=='__main__':unittest.main()

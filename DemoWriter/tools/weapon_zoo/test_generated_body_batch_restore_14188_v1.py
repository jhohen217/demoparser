"""Real pawn/RTTI/pause sampling with only process-memory and OS I/O replaced.

Synthetic positive zero fixtures are not native qualification evidence.
"""
import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.weapon_zoo import read_owned_generated_body_state_14188_v1 as m
from tools.weapon_zoo import qualify_generated_body_zero_restore_14188_v1 as q
from tools.weapon_zoo.test_read_owned_awp_phase_operands_14188_v5 import fixture as body_fixture
from tools.weapon_zoo.test_engine_pause_two_pass_14188_v1 import Memory as ClockMemory, CLIENT, ENGINE, context as clock_context

CONTRACT=m.ROOT/'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/ten-actor-native-contract-v1.json'

def batch_fixture():
    contract=json.loads(CONTRACT.read_text());schema=m.verify()[0]
    r,args,old_scene,*_=body_fixture();system,client,extent=args[1:4]
    for i,a in enumerate(contract['actors']):
        entity=0x50000000+i*0x10000;body=0x60000000+i*0x10000;scene=0x70000000+i*0x10000;name=0x80000003+i*0x10000
        chunk=0x26000000;record=chunk+112*(a['entity']%512)
        r.u(system+0x10+8*(a['entity']//512),chunk)
        r.u(record,entity);r.u(record+0x10,a['full_handle'],'I');r.u(entity+0x10,record)
        r.u(entity,client+0x10100);r.u(entity+48,body);r.u(entity+816,scene)
        r.u(body,client+0x16000);r.u(scene,client+m.base.SCENE_TYPES['.?AVCSkeletonInstance@@'][0])
        r.u(scene+48,entity);r.u(scene+56,0);r.u(scene+320+168,name);r.names[name]=a['model']
        r.put(scene+184,struct.pack('<3f',0,145,0));r.put(scene+320+232,bytes(12));r.u(scene+320+244,0,'I')
    cm=ClockMemory();old_read=r.read
    cm.memory[client+0x222BE98]=cm.memory[CLIENT+0x222BE98]
    for i in range(8):cm.memory[client+0x222BE98+i]=cm.memory[CLIENT+0x222BE98+i]
    def read(a,n):
        if a in cm.memory:return cm.read(a,n)
        return old_read(a,n)
    r.read=read
    r.clock=cm
    ctx=clock_context();ctx['modules']['client.dll']=(client,m.owned.GAME/'csgo/bin/win64/client.dll')
    return r,system,client,ENGINE,extent,schema,contract,ctx

def raw_fixture():
    r,system,client,engine,extent,schema,contract,ctx=batch_fixture()
    result=m.acquire(r,system,client,engine,extent,schema,contract['actors'],lambda:ctx,ctx)
    return {'schema':m.SCHEMA_NAME,'candidate_sha256':contract['candidate_sha256'],'public_tick':None,
            'native_function_calls':0,'process_memory_writes':0,'images':0,'acceptance':False,
            'engine_pause_two_pass':result,'before':result['before'],'after':result['after']},contract

class ReaderTests(unittest.TestCase):
    def test_real_batch_two_pass_all_models_and_engine_brackets(self):
        raw,contract=raw_fixture();proof=raw['engine_pause_two_pass']
        self.assertEqual([r['entity'] for r in raw['before']],m.PAWNS)
        self.assertEqual({r['manifest_bone_count'] for r in raw['before']},{86,94})
        self.assertEqual(raw['before'],raw['after']);self.assertEqual(len(proof['observations']),3)
        self.assertFalse(proof['strict_client_cursor_equal'])
        self.assertTrue(all(r['skeleton_buffer_read'] is False for r in raw['before']))
        self.assertEqual(len(q.validate_rows(raw,contract)),10)

    def test_same_index_wrong_generation_refused_by_actual_identity(self):
        r,s,c,e,n,schema,contract,ctx=batch_fixture();actor=contract['actors'][0]
        r.u(0x26000000+112*actor['entity']+0x10,actor['full_handle']+(1<<15),'I')
        with self.assertRaisesRegex(ValueError,'generation'):
            m.sample_pawn(r,s,c,n,schema,actor)

    def test_wrong_model_nan_parent_and_moving_scene_refused(self):
        for mode in ('model','nan','parent','moving_scene'):
            with self.subTest(mode=mode):
                r,s,c,e,n,schema,contract,ctx=batch_fixture();a=contract['actors'][0];scene=0x70000000
                if mode=='model':r.names[0x80000003]=m.base.SAS_MODEL.replace('ctm_sas','tm_phoenix')
                if mode=='nan':r.put(scene+320+232,struct.pack('<3I',0,0,0x7fc00000))
                if mode=='parent':r.u(scene+56,0x90000000)
                if mode=='moving_scene':
                    original=r.read
                    def read(address,count):
                        data=original(address,count)
                        if address==scene+320+232:r.u(0x50000000+816,scene+0x1000)
                        return data
                    r.read=read
                with self.assertRaises(ValueError) as caught:m.sample_pawn(r,s,c,n,schema,a)
                self.assertIn('expected',caught.exception.generated_body_operand_evidence)

    def test_actual_engine_change_and_second_pass_pawn_change_refused(self):
        for mode in ('engine','body'):
            r,s,c,e,n,schema,contract,ctx=batch_fixture();original=m.sample_pawn;calls=0
            def sample(*args):
                nonlocal calls
                row=original(*args);calls+=1
                if calls==10:
                    if mode=='body':r.put(0x70000000+320+232,struct.pack('<3f',0,0,1))
                    else:
                        playback=m.helper.raw.pause.read_snapshot(m.helper.raw.MemoryAPI(r),e)['playbackObject']
                        current=struct.unpack('<i',r.read(int(playback,0)+0x398,4))[0]
                        r.clock.put(int(playback,0)+0x398,'i',current+1)
                return row
            with patch.object(m,'sample_pawn',side_effect=sample),self.assertRaises(ValueError):
                m.acquire(r,s,c,e,n,schema,contract['actors'],lambda:ctx,ctx)

    def test_actual_capture_error_closes_reader(self):
        class R:
            def close(self):self.closed=True
        r=R();r.closed=False
        class A:
            pid=123;expected_process_start_utc_ticks=123;owner_token='n14185_owner_fixture'
            contract=CONTRACT;contract_sha256=m.sha(CONTRACT)
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch',prefix='generated-body-capture-test-') as directory:
            A.output=Path(directory)/'never-emitted.json'
            with patch.object(m,'verify',return_value=(m.verify()[0],{})),patch.object(m.build,'verify_inputs',return_value={}),\
                 patch.object(m.build,'Reader',return_value=r),patch.object(m.owned,'owned_process',side_effect=ValueError('foreign owner')):
                with self.assertRaisesRegex(ValueError,'foreign owner'):m.capture(A())
            self.assertTrue(r.closed);self.assertFalse(A.output.exists())

class QualificationTests(unittest.TestCase):
    def test_twenty_samples_positive_fixture_and_missing_scope_refusal(self):
        raw,contract=raw_fixture()
        rows=[{'public_tick':t,**r} for t in (1548,2548) for r in q.validate_rows(raw,contract)]
        self.assertEqual(len(rows),20)
        bad=copy.deepcopy(raw);bad['before'].pop()
        with self.assertRaises(ValueError):q.validate_rows(bad,contract)

    def test_nonzero_negativezero_nonfinite_and_typed_bool_refused(self):
        raw,contract=raw_fixture()
        for value in (1.0,-0.0,float('nan')):
            bad=copy.deepcopy(raw)
            for rows in (bad['before'],bad['after'],bad['engine_pause_two_pass']['before'],bad['engine_pause_two_pass']['after']):
                rows[0]['model_state_root_offsets_raw_hex']=struct.pack('<3f',0,0,value).hex()
                rows[0]['model_state_root_offsets_f32']=[0.0,0.0,value]
            with self.subTest(value=value),self.assertRaises(ValueError):q.validate_rows(bad,contract)
        with self.assertRaises(ValueError):q.typed_f32(bytes(12).hex(),[False,0.0,0.0],'XYZ')

    def test_external_actual_dictionary_bracket_is_required(self):
        q.exact_public_bracket([{'tick':2548,'stable_reads':[2548,2548]}]*2,2548)
        for bad in ([2548,2548],[{'tick':2548,'stable_reads':[2548,2549]}]*2,[{'tick':True,'stable_reads':[True,True]}]*2):
            with self.assertRaises(ValueError):q.exact_public_bracket(bad,2548)

    def test_actor_model_generation_contract_mutation_refused(self):
        contract=json.loads(CONTRACT.read_text())
        for key,value in [('serial',contract['actors'][0]['serial']+1),('model','agents/models/tm_phoenix/tm_phoenix.vmdl')]:
            bad=copy.deepcopy(contract);bad['actors'][0][key]=value
            with self.assertRaises(ValueError):m.contract_check(bad)

if __name__=='__main__':unittest.main()

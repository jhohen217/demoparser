"""Actual cache/body/type guards with only OS and memory I/O replaced."""
import copy,json,math,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools.weapon_zoo import read_owned_evaluated_pose_cache_14188_v1 as m
from tools.weapon_zoo.test_read_owned_awp_phase_operands_14188_v5 import fixture as original_fixture
from tools.weapon_zoo.test_engine_pause_two_pass_14188_v1 import Memory as ClockMemory,CLIENT,ENGINE,context as clock_context

def fixture():
    r,args,scene,bones,mask,pawn,system,client,extent=original_fixture()
    schema,models,_=m.verify()
    def model(path):return next(x for x in models if x['model']==path)
    bmodel=model(m.base.SAS_MODEL)
    body={'entity':326,'class_id':41,'serial':689,'full_handle':22577478,'model':m.base.SAS_MODEL,
          'manifest_bone_count':94,'bone_order_sha256':bmodel['bone_order_sha256']}
    r.put(mask,((1<<94)-1).to_bytes(12,'little'))
    for i in range(94):r.put(bones+32*i,struct.pack('<8f',float(i),2,3,1,0,0,0,1))
    weapons=[]
    for j,item in enumerate([9,42,43,45,61]):
        index=600+j;serial=300+j;e=0x40000000+j*0x10000;component=e+0x3000;ws=e+0x4000
        buf=e+0x5000;bits=e+0x6000;name=e+0x7003
        wm=model(m.WEAPON_MODELS[item]);count=len(wm['names']);handle=(serial<<15)|index
        w={'entity':index,'class_id':184+j,'serial':serial,'full_handle':handle,
           'model':wm['model'],'manifest_bone_count':count,'bone_order_sha256':wm['bone_order_sha256'],
           'rtti':m.WEAPON_TYPES[item],'item_definition_index':item,'subclass_id':100+j,
           'owner_full_handle':22577478,'required_bone_index':0,'required_bone_name':'weapon'}
        weapons.append(w)
        chunk=0x27000000;r.u(system+0x10+8*(index//512),chunk)
        record=chunk+112*(index%512);r.u(record,e);r.u(record+0x10,handle,'I');r.u(e+0x10,record)
        vt=0x30000+j*0x100;col=0x40000+j*0x100;typ=0x50000+j*0x100
        r.u(e,client+vt);r.u(client+vt-8,client+col)
        r.put(client+col,struct.pack('<6I',1,0,0,typ,0x888,col));r.names[client+typ+16]=w['rtti']
        r.u(e+48,component);r.u(component,client+0x16000)
        r.u(e+816,ws);r.u(ws,client+m.base.SCENE_TYPES['.?AVCSkeletonInstance@@'][0])
        r.u(ws+48,e);r.u(ws+56,scene);r.u(ws+320+168,name);r.names[name]=wm['model']
        r.u(e+schema['C_BaseEntity']['fields']['m_hOwnerEntity'],22577478,'I')
        r.u(e+schema['C_BaseEntity']['fields']['m_nSubclassID'],w['subclass_id'],'I')
        r.u(e+4752+80+442,item,'H')
        r.u(ws+0x1d4,count,'H');r.u(ws+0x1c0,buf);r.u(ws+0x1c8,bits)
        r.put(bits,(1).to_bytes(((count+31)//32)*4,'little'))
        r.put(buf,struct.pack('<8f',1,2,3,1,0,0,0,1))
    services=0x39000000;r.u(pawn+4848,services);r.u(services+96,weapons[1]['full_handle'],'I')
    return r,system,client,extent,schema,body,weapons,scene,bones,mask

class CacheTests(unittest.TestCase):
    def test_actual_full94_and_five_named_roots_retains_unused_invalid_knife(self):
        r,s,c,n,sc,b,w,*_=fixture();v=m.sample(r,s,c,n,sc,b,w)
        self.assertEqual(len(v['body_cache']['transforms']),94)
        self.assertTrue(v['body_cache']['all_bones_valid'])
        self.assertEqual(len(v['weapons']),5)
        self.assertEqual(v['weapons'][1]['cache']['unused_invalid_indices'],[1,2])
        self.assertFalse(v['weapons'][1]['cache']['all_bones_valid'])
        self.assertEqual(v['body_cache']['transforms']['93'][3],93)
        self.assertEqual(v['phase'],m.PHASE)
        self.assertFalse(v['renderer_output_correction_applied'])

    def test_body_mask_count_nonfinite_stale_generation_and_type_refused(self):
        for kind in ('mask','count','nan','generation','type','parent','model'):
            r,s,c,n,sc,b,w,scene,bones,mask=fixture()
            if kind=='mask':r.put(mask,((1<<94)-1-(1<<93)).to_bytes(12,'little'))
            elif kind=='count':r.u(scene+0x1d4,93,'H')
            elif kind=='nan':r.u(bones+32*93,0x7fc00000,'I')
            elif kind=='generation':r.u(0x26000000+112*326+0x10,b['full_handle']+(1<<15),'I')
            elif kind=='type':r.names[c+0x18000+16]='.?AVCBodyComponentSkeletonInstance@@'
            elif kind=='parent':r.u(scene+56,0x12340000)
            else:r.names[0x2d500003]='wrong/model.vmdl'
            with self.subTest(kind=kind),self.assertRaises(ValueError) as e:m.sample(r,s,c,n,sc,b,w)
            self.assertTrue(hasattr(e.exception,'evaluated_pose_cache_evidence'))

    def test_fresh_buffer_mask_pointer_and_owner_rereads_are_hard(self):
        for kind in ('buffer','mask','owner'):
            r,s,c,n,sc,b,w,scene,bones,mask=fixture();original=r.read;changed=False
            def read(address,count):
                nonlocal changed
                result=original(address,count)
                if not changed and address==bones+32*93:
                    changed=True
                    if kind=='buffer':r.u(scene+0x1c0,bones+0x10000)
                    elif kind=='mask':r.u(scene+0x1c8,mask+0x10000)
                    else:r.u(0x40000000+sc['C_BaseEntity']['fields']['m_hOwnerEntity'],22577479,'I')
                return result
            r.read=read
            with self.subTest(kind=kind),self.assertRaises(ValueError):m.sample(r,s,c,n,sc,b,w)

    def test_required_weapon_root_bit_and_finite_scale_quaternion(self):
        for kind in ('bit','scale','quaternion'):
            r,s,c,n,sc,b,w,*_=fixture();ws=0x40004000;buf=0x40005000
            if kind=='bit':r.u(0x40006000,0,'I')
            else:r.u(buf+(12 if kind=='scale' else 28),0x7f800000,'I')
            with self.subTest(kind=kind),self.assertRaises(ValueError):m.sample(r,s,c,n,sc,b,w)

    def test_actual_three_engine_brackets_and_two_full_passes(self):
        r,s,c,n,sc,b,w,*_=fixture();cm=ClockMemory();old=r.read
        for i in range(8):cm.memory[c+0x222be98+i]=cm.memory[CLIENT+0x222be98+i]
        r.read=lambda address,count:cm.read(address,count) if address in cm.memory else old(address,count)
        ctx=clock_context();ctx['modules']['client.dll']=(c,m.owned.GAME/'csgo/bin/win64/client.dll')
        v=m.acquire(r,s,c,ENGINE,n,sc,b,w,lambda:ctx,ctx)
        self.assertEqual(v['before'],v['after']);self.assertEqual(len(v['observations']),3)
        self.assertTrue(v['engine_pause_qualified']);self.assertFalse(v['strict_client_cursor_equal'])

    def test_matrix_conversion_translation_scale_and_quaternion(self):
        mat=m.matrix_from_raw(struct.pack('<8f',10,20,30,2,0,0,math.sqrt(.5),math.sqrt(.5)))
        for actual,expected in zip(mat,[0,-2,0,10,2,0,0,20,0,0,2,30]):self.assertAlmostEqual(actual,expected,places=6)
        with self.assertRaises(ValueError):m.matrix_from_raw(bytes(31))

    def test_typed_bool_generation_and_required_index_refused(self):
        r,s,c,n,sc,b,w,*_=fixture();models=m.verify()[1]
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch',prefix='cache-contract-test-') as directory:
            demo=Path(directory)/'fixture.dem';demo.write_bytes(b'CPU SYNTHETIC fixture')
            contract={'schema':'evaluated-pose-cache-contract.14188.v1','phase':m.PHASE,'acceptance':False,
              'demo':{'path':str(demo),'sha256':m.sha(demo)},'public_tick':1549,'pins':{str(demo):m.sha(demo)},
              'body':b,'weapons':w,'active_weapon_full_handle':w[1]['full_handle']}
            self.assertEqual(len(m.contract_check(contract,models)[1]),5)
            for key,value in [('serial',True),('required_bone_index',False),('full_handle',w[0]['full_handle']+(1<<15))]:
                bad=copy.deepcopy(contract);bad['weapons'][0][key]=value
                with self.subTest(key=key),self.assertRaises(ValueError):m.contract_check(bad,models)

    def test_actual_capture_success_all_context_modules_and_reader_finally(self):
        r,system,client,extent,schema,b,w,*_=fixture();cm=ClockMemory();old=r.read
        for i in range(8):cm.memory[client+0x222be98+i]=cm.memory[CLIENT+0x222be98+i]
        r.read=lambda address,count:cm.read(address,count) if address in cm.memory else old(address,count)
        r.closed=False
        r.close=lambda:setattr(r,'closed',True)
        r.verified_engine2_service=lambda engine:(0,system,0,0)
        r.verified_client_entity_system=lambda client,system:{'fixture_join':True}
        modules={'client.dll':(client,m.owned.GAME/'csgo/bin/win64/client.dll'),
                 'engine2.dll':(ENGINE,m.owned.GAME/'bin/win64/engine2.dll'),
                 'animationsystem.dll':(0x190000000,m.owned.GAME/'bin/win64/animationsystem.dll')}
        exe={'path':str(m.owned.EXE.resolve()),'sha256':m.owned.EXE_SHA}
        owner=clock_context()['owner']
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch',prefix='cache-capture-test-') as directory:
            demo=Path(directory)/'fixture.dem';demo.write_bytes(b'SYNTHETIC CPU demo')
            contract={'schema':'evaluated-pose-cache-contract.14188.v1','phase':m.PHASE,'acceptance':False,
              'demo':{'path':str(demo),'sha256':m.sha(demo)},'public_tick':1549,'pins':{str(demo):m.sha(demo)},
              'body':b,'weapons':w,'active_weapon_full_handle':w[1]['full_handle']}
            path=Path(directory)/'contract.json';path.write_text(json.dumps(contract))
            class A:pid=123;expected_process_start_utc_ticks=123;owner_token='n14185_owner_fixture'
            a=A();a.contract=path;a.contract_sha256=m.sha(path);a.output=Path(directory)/'out.json'
            with patch.object(m.build,'Reader',return_value=r),patch.object(m.owned,'owned_process',return_value=owner),\
                 patch.object(m.helper.raw,'exact_executable',return_value=exe),\
                 patch.object(m.base.v4.v2.v1,'modules',return_value=modules),\
                 patch.object(m.base.v4.v2,'qualify_loaded_modules',return_value={'fixture_hash_qualification':True}),\
                 patch.object(m.owned,'module_size',return_value=extent):
                result=m.capture(a)
            self.assertTrue(r.closed);self.assertFalse(a.output.exists())
            self.assertEqual(result['before'],result['after'])
            self.assertEqual(len(result['engine_pause_two_pass']['observations']),3)
            self.assertEqual(result['phase'],m.PHASE)
            self.assertFalse(result['acceptance']);self.assertFalse(result['callback_phase_qualified'])

    def test_actual_capture_owner_error_closes_reader_and_no_output(self):
        class Reader:
            closed=False
            def close(self):self.closed=True
        reader=Reader()
        r,s,c,n,sc,b,w,*_=fixture()
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch',prefix='cache-capture-test-') as directory:
            path=Path(directory)/'contract.json';path.write_text('{"pins":{}}')
            class A:pid=123;expected_process_start_utc_ticks=123;owner_token='n14185_owner_fixture'
            a=A();a.contract=path;a.contract_sha256=m.sha(path);a.output=Path(directory)/'out.json'
            with patch.object(m,'contract_check',return_value=(b,w)),\
                 patch.object(m.build,'Reader',return_value=reader),patch.object(m.owned,'owned_process',side_effect=ValueError('foreign owner')):
                with self.assertRaisesRegex(ValueError,'foreign owner'):m.capture(a)
            self.assertTrue(reader.closed);self.assertFalse(a.output.exists())

if __name__=='__main__':unittest.main()

import importlib.util, struct, unittest, sys, types, ctypes as C
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

MODPATH=Path(__file__).with_name('read_owned_live_inventory_14188_v1.py')
spec=importlib.util.spec_from_file_location('live_inventory_v1',MODPATH);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Memory:
    def __init__(self): self.mem={}
    def put(self,addr,data): self.mem.update({addr+i:b for i,b in enumerate(data)})
    def read(self,addr,n):
        try:return bytes(self.mem[addr+i] for i in range(n))
        except KeyError:return None

def pack32(v):return struct.pack('<I',v)
def row_identity(handle,index,rtti,entity):return {'valid':True,'handle':handle,'index':index,'entity':hex(entity),'rtti':{'name':rtti}}
def fixture():
    r=Memory(); pawnidx=200; ctlidx=101; pfull=pawnidx|(7<<15); cfull=ctlidx|(9<<15); pawne=0x200000; ctle=0x210000
    r.put(pawne+0x14bc,pack32(cfull));r.put(pawne+0x3e7,b'\x03\xff\xfe\xfd');r.put(ctle+0x6bc,pack32(pfull));r.put(ctle+0x92c,pack32(pfull));r.put(ctle+0x6fc,b'Exact CT\0');r.put(ctle+1936,b'\x01')
    knife=300|(3<<15); awp=301|(4<<15); knifee='0x220000'; awpe='0x230000'
    pawn={'valid':True,'handle':pfull,'index':pawnidx,'entity':hex(pawne),'rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
    ctl={'valid':True,'handle':cfull,'index':ctlidx,'entity':hex(ctle),'rtti':{'name':'.?AVCCSPlayerController@@'}}
    def w(handle,index,e,rtti,item,sub):return {'identity':{'valid':True,'handle':handle,'index':index,'entity':e,'rtti':{'name':rtti}},'rtti':rtti,'presentation':{'owner':{'valid':True,'handle':pfull},'scene_owner':e},'econ_identity':{'item_definition_index':item,'subclass_id':sub}}
    pawrow={'pawn':pawn,'presentation':{'scene_model_name':'agents/models/ctm_sas/ctm_sas.vmdl'},'active_weapon':{'valid':True,'handle':knife,'rtti':{'name':'.?AVC_Knife@@'}}}
    snap={'player_pawns':[pawrow],'world_weapons':[w(knife,300,knifee,'.?AVC_Knife@@',42,294910436),w(awp,301,awpe,'.?AVC_WeaponAWP@@',9,2473296462)]}
    idmap={ctlidx:ctl}
    ident=lambda reader,system,index,client,size:idmap[index]
    return r,pfull,cfull,pawne,ctle,knife,awp,snap,ident

def capture_harness(tmp):
    mem,pfull,cfull,pawne,ctle,knife,awp,snap,ident=fixture()
    exe=tmp/'cs2.exe';exe.write_bytes(b'fake exe');game=tmp/'game';(game/'csgo/bin/win64').mkdir(parents=True);(game/'bin/win64').mkdir(parents=True)
    client_path=game/'csgo/bin/win64/client.dll';engine_path=game/'bin/win64/engine2.dll';client_path.write_bytes(b'c');engine_path.write_bytes(b'e')
    client=0x100000;engine=0x200000;system=0x300000;join={'join':'stable'};owner={'created_utc_ticks':123,'owner_token':'n14185_owner_test'}
    class FakeReader(Memory):
        def __init__(self):
            super().__init__();self.mem=mem.mem;self.handle=1;self.closed=False;self.k=SimpleNamespace()
            def query(_handle,_flags,buffer,length_ptr):
                buffer.value=str(exe);C.cast(length_ptr,C.POINTER(C.c_ulong)).contents.value=len(str(exe));return 1
            self.k.QueryFullProcessImageNameW=query
        def module_sha256(self,base):return (base,m.EXPECTED_CLIENT if base==client else m.EXPECTED_ENGINE)
        def verified_engine2_service(self,base):return (None,system,None,m.EXPECTED_ENGINE)
        def verified_client_entity_system(self,base,svc):return join
        def close(self):self.closed=True
    reader=FakeReader()
    modules={'client.dll':(client,client_path),'engine2.dll':(engine,engine_path)}
    observer=SimpleNamespace(__file__=str(tmp/'observer.py'),SCHEMA=tmp/'observer-schema.json',verify_inputs=lambda:None)
    sceneproof=tmp/'scene-proof.json'
    owned=SimpleNamespace(__file__=str(tmp/'owned.py'),EXE=exe,EXE_SHA='EXE',GAME=game,observer=observer,SCENE_PROOF=sceneproof)
    owned.owned_process=lambda _r,_ticks,_token:owner
    owned.loaded_modules=lambda _r:modules
    owned.module_size=lambda _r,_base:0x100000
    clock_rows=iter([{'client_tick':100,'client_time':1.0,'client_frame':1},{'client_tick':101,'client_time':1.015625,'client_frame':2},{'client_tick':102,'client_time':1.03125,'client_frame':3},{'client_tick':103,'client_time':1.046875,'client_frame':4}])
    owned.clock=lambda *_args:next(clock_rows)
    build=SimpleNamespace(__file__=str(tmp/'build.py'),CLIENT_SHA256=m.EXPECTED_CLIENT,ENGINE2_SHA256=m.EXPECTED_ENGINE,
        verify_inputs=lambda:{},Reader=lambda _pid:reader)
    ident.__module__='fake_identity_module';identity_mod=types.ModuleType(ident.__module__);identity_mod.__file__=str(tmp/'identity.py');sys.modules[ident.__module__]=identity_mod
    census=SimpleNamespace(__file__=str(tmp/'census.py'),identity=ident,stable_identity_census=lambda *_a,**_k:snap)
    world=SimpleNamespace(build=build,owned=owned,census=census,cursor=lambda c:c)
    ctrl_proof=tmp/'reader-static-anchors-v1.json';ctrl=SimpleNamespace(PROOF=ctrl_proof,PROOF_SHA='controller-proof',verify_schema=lambda:None)
    sha_map={str(m.WORLD):m.WORLD_SHA,str(m.SCHEMA):m.SCHEMA_SHA,str(m.PROOF):m.PROOF_SHA,
        str(m.CONTROLLER_READER):m.CONTROLLER_SHA,str(ctrl_proof):'controller-proof',str(exe):'EXE'}
    def fake_sha(path):return sha_map.get(str(path),'fixture-pin')
    def fake_load(path,name):return world if Path(path)==m.WORLD else ctrl
    return reader,owner,modules,system,join,SimpleNamespace(pid=1,expected_process_start_utc_ticks=123,owner_token=owner['owner_token'],
        actor_name=None,local_controller=True,require_sas=True),fake_sha,fake_load

class LiveInventoryTests(unittest.TestCase):
    def test_reciprocal_controller_and_inventory_projection(self):
        r,pfull,cfull,_,_,knife,awp,s,ident=fixture(); rows=m.controller_map(r,0,0,0,s,ident,{'C_BaseEntity':{'fields':{'m_iTeamNum':999}}},{'m_hController':0x14bc,'m_hPawn':0x6bc,'m_hPlayerPawn':0x92c,'m_iszPlayerName':0x6fc,'m_bIsLocalPlayerController':1936})
        selected=m.compare_actor_inventory(rows,rows,'Exact CT')
        self.assertEqual(selected['pawn_full_handle'],pfull);self.assertEqual(selected['active_full_handle'],knife)
        self.assertEqual(m.selected_projection(rows,local_controller=True)['controller_full_handle'],cfull)
        self.assertEqual({w['full_handle'] for w in selected['weapons']},{knife,awp})
        self.assertEqual(selected['model'],'agents/models/ctm_sas/ctm_sas.vmdl')

    def test_live_clock_can_advance_without_affecting_inventory_equality(self):
        a={'name':'Exact CT','pawn_full_handle':1,'team':3,'model':'sas','active_full_handle':2,'weapons':[]}
        passes=iter([[a],[dict(a)]]);clocks=iter([{'tick':100,'time':1.5},{'tick':101,'time':1.515625},{'tick':102,'time':1.53125},{'tick':103,'time':1.546875}])
        first,second,selected,observed,contexts=m.two_inventory_samples(lambda:next(passes),lambda:next(clocks),'Exact CT',guard=lambda:{'owner':'same'})
        self.assertEqual((first[0],second[0],selected),(a,a,a));self.assertEqual([x['tick'] for x in observed],[100,101,102,103]);self.assertEqual(len(contexts),4)

    def test_inventory_mutation_rejected(self):
        a={'name':'Exact CT','pawn_full_handle':1,'team':3,'model':'sas','active_full_handle':2,'weapons':[{'full_handle':2}]}
        b={**a,'weapons':[{'full_handle':2},{'full_handle':3}]}
        with self.assertRaisesRegex(ValueError,'changed between samples'):m.compare_actor_inventory([a],[b],'Exact CT')

    def test_active_generation_change_rejected(self):
        a={'name':'Exact CT','pawn_full_handle':1,'team':3,'model':'sas','active_full_handle':2,'weapons':[]}
        b={**a,'active_full_handle':2+(1<<15)}
        with self.assertRaisesRegex(ValueError,'changed between samples'):m.compare_actor_inventory([a],[b],'Exact CT')

    def test_ambiguous_name_rejected(self):
        a={'name':'Exact CT','pawn_full_handle':1,'team':3,'model':'sas','active_full_handle':2,'weapons':[]}
        with self.assertRaisesRegex(ValueError,'ambiguous'):m.selected_projection([a,{**a,'pawn_full_handle':4}],'Exact CT')

    def test_nonreciprocal_controller_rejected(self):
        r,pfull,cfull,_,ctle,_,_,s,ident=fixture();r.put(ctle+0x92c,pack32(pfull+1))
        with self.assertRaisesRegex(ValueError,'reciprocity'):m.controller_map(r,0,0,0,s,ident,{'C_BaseEntity':{'fields':{'m_iTeamNum':999}}},{'m_hController':0x14bc,'m_hPawn':0x6bc,'m_hPlayerPawn':0x92c,'m_iszPlayerName':0x6fc,'m_bIsLocalPlayerController':1936})

    def test_duplicate_weapon_full_handle_rejected(self):
        r,_,_,_,_,knife,_,s,ident=fixture();s['world_weapons'].append(dict(s['world_weapons'][0]))
        with self.assertRaisesRegex(ValueError,'Duplicate owned'):m.controller_map(r,0,0,0,s,ident,{'C_BaseEntity':{'fields':{'m_iTeamNum':999}}},{'m_hController':0x14bc,'m_hPawn':0x6bc,'m_hPlayerPawn':0x92c,'m_iszPlayerName':0x6fc,'m_bIsLocalPlayerController':1936})

    def test_clock_is_not_part_of_selected_projection(self):
        a={'name':'Exact CT','pawn_full_handle':1,'team':3,'model':'sas','active_full_handle':2,'weapons':[]}
        self.assertEqual(m.compare_actor_inventory([a],[dict(a)],'Exact CT'),a)

    def test_local_controller_selection_requires_unique_fresh_flag(self):
        a={'name':'A','is_local_controller':True,'pawn_full_handle':1};b={'name':'B','is_local_controller':False,'pawn_full_handle':2}
        self.assertEqual(m.selected_projection([a,b],local_controller=True),a)
        with self.assertRaisesRegex(ValueError,'absent or ambiguous'):m.selected_projection([a,{**b,'is_local_controller':True}],local_controller=True)

    def test_context_change_between_passes_rejected(self):
        a={'name':'Exact CT','pawn_full_handle':1,'team':3,'model':'sas','active_full_handle':2,'weapons':[]}
        guards=iter([{'system':1},{'system':1},{'system':1},{'system':2}])
        clocks=iter([{'tick':1},{'tick':2},{'tick':3},{'tick':4}])
        with self.assertRaisesRegex(ValueError,'context changed within'):
            m.two_inventory_samples(lambda:[a],lambda:next(clocks),'Exact CT',guard=lambda:next(guards))

    def test_actual_capture_accepts_advancing_live_clock_and_closes_reader(self):
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as td:
            reader,*rest=capture_harness(Path(td));args,sha_fn,load_fn=rest[-3:]
            owned=load_fn(m.WORLD,'world').owned
            with patch.object(m,'sha',sha_fn),patch.object(m,'load',load_fn),patch.object(owned,'EXE_SHA','EXE'):
                result=m.capture(args)
            self.assertTrue(result['two_inventory_samples_equal']);self.assertEqual(result['selected']['team'],3)
            self.assertEqual(len(result['raw_clock_diagnostics']),4)
            self.assertEqual([c['client_tick'] for c in result['raw_clock_diagnostics']],[100,101,102,103])
            self.assertTrue(reader.closed)

    def test_actual_capture_rejects_inventory_change_and_closes_reader(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            reader,*rest=capture_harness(Path(td));args,sha_fn,load_fn=rest[-3:]
            world=load_fn(m.WORLD,'world');calls={'n':0};orig=world.census.stable_identity_census
            def changed(*a,**k):
                calls['n']+=1;result=orig(*a,**k)
                if calls['n']==2:result['world_weapons']=result['world_weapons'][:-1]
                return result
            world.census.stable_identity_census=changed
            owned=world.owned
            with patch.object(m,'sha',sha_fn),patch.object(m,'load',load_fn),patch.object(owned,'EXE_SHA','EXE'):
                with self.assertRaisesRegex(ValueError,'changed between samples'):m.capture(args)
            self.assertTrue(reader.closed)

    def test_actual_capture_rejects_owner_change_and_closes_reader(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            reader,*rest=capture_harness(Path(td));args,sha_fn,load_fn=rest[-3:]
            owned=load_fn(m.WORLD,'world').owned;count={'n':0}
            def owner_changed(*_args):
                count['n']+=1
                return {'created_utc_ticks':123,'owner_token':'n14185_owner_test' if count['n']<3 else 'n14185_owner_foreign'}
            owned.owned_process=owner_changed
            with patch.object(m,'sha',sha_fn),patch.object(m,'load',load_fn),patch.object(owned,'EXE_SHA','EXE'):
                with self.assertRaisesRegex(ValueError,'Owner/modules/entity-system context changed'):m.capture(args)
            self.assertTrue(reader.closed)

if __name__=='__main__':unittest.main()

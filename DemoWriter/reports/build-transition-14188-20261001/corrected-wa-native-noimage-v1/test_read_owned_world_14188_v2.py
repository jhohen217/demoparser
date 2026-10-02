"""Production acquire path; external memory/census APIs are isolated CPU fixtures."""
import copy,importlib.util,json,types,unittest
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parent
def mod(name,file):
    s=importlib.util.spec_from_file_location(name,D/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=mod('world_v2','read_owned_world_14188_v2.py');flow=mod('world_fixture','test_noimage_flow_14188_v5.py')
old=mod('world_old_tests','test_read_owned_world_14188_v1.py')
old.m=m
class Existing(old.Tests):pass
class Acquire(unittest.TestCase):
    def acquire(self,fail=False,cursor_change=False):
        r=flow.native_fixture(json.loads(json.dumps(flow.m.expected_at(2178))),95);snap=r['after'];snap.update(world_weapons=[],hud_models=[])
        ids={};memory={};schema=json.loads(m.SCHEMA.read_text())['classes'];b=schema['C_BaseEntity']['fields'];n=schema['CGameSceneNode']['fields']
        for p,a in zip(snap['player_pawns'],r['actor_summaries']):
            i=p['pawn'];i.update(valid=True,rtti={'name':'.?AVC_CSPlayerPawn@@'},identity=hex(int(i['entity'],0)+64));ids[i['index']]=i
            w=a['summary']['active'];w['presentation']['owner']={**i};p['active_weapon']={**w['identity'],'valid':True};snap['world_weapons'].append(w);snap['hud_models']+=a['summary']['HUD_weapon_proxies_for_exact_active']
            for h in a['summary']['HUD_weapon_proxies_for_exact_active']:h['rtti']='.?AVC_CS2HudModelWeapon@@'
            pawn=int(i['entity'],0);scene=int(p['presentation']['scene'],0);memory[pawn+b['m_pGameSceneNode']]=scene;memory[scene+n['m_pOwner']]=pawn
        count=0;seen=[]
        def clock(*a):
            nonlocal count
            count+=1;return {'pointer':1,'client_frame':count,'client_tick':100+(count>=4 and cursor_change),'client_time':1.0}
        def supplemental(reader,identity,client,clientsha,resolve,clock_context,cap):
            seen.append(identity['index']);self.assertEqual(resolve(identity['index']),identity);self.assertEqual(cap,8);self.assertEqual(clientsha,m.build.CLIENT_SHA256)
            if fail and identity['index']==95:raise ValueError('ancillary unavailable')
            return {'identity':identity,'cap':cap,'no_native_calls_or_writes':True,'raw_clock_bracket':[clock_context()]}
        diag=types.SimpleNamespace(snapshot=lambda *a,**kw:{'interpolation_banks':[{'variables':{'entries':[]}}]})
        hist=types.SimpleNamespace(snapshot=lambda *a,**kw:{'measured':True})
        render=types.SimpleNamespace(snapshot=supplemental)
        def loaded(path,name):return render if path==m.RENDER_OBJECTS else diag if path==m.READINESS else hist
        with patch.object(m.census,'stable_identity_census',side_effect=lambda *a,**kw:copy.deepcopy(snap)),patch.object(m.census,'compare_stable_identity_snapshots',return_value={'verified':True}),patch.object(m.census,'identity',side_effect=lambda reader,system,i,client,size:ids[i]),patch.object(m.owned,'clock',side_effect=clock),patch.object(m.owned,'pointer',side_effect=lambda reader,address:memory[address]),patch.object(m.owned.observer,'read_state',return_value={'local_current_pawn':{'observer':{'target':{'handle':ids[95]['handle']},'mode_u8':3}}}),patch.object(m,'raw_component',return_value={'excluded_from_stable_admission':True}),patch.object(m,'load',side_effect=loaded):
            return m.acquire(object(),flow.pf.BASE,1,0x3000000,schema,95),seen
    def test_actual_acquire_all10_supplement_fullidentity_API_shape_frame_progress_allowed(self):
        r,seen=self.acquire();self.assertEqual(set(seen),set(flow.m.ROSTER));self.assertEqual(len(r['render_object_observations']),10);self.assertTrue(all(x['qualified'] for x in r['render_object_observations']));self.assertFalse(r['same_render_frame']);self.assertTrue(r['comparison']['verified']);self.assertTrue(r['ancillary_excluded_from_stable_admission']);self.assertTrue(r['observer_target_is_census_target'])
    def test_actual_acquire_ancillary_failure_kept_without_invented_readiness(self):
        r,seen=self.acquire(fail=True);row=next(x for x in r['render_object_observations'] if x['source_pawn']==95);self.assertFalse(row['qualified']);self.assertEqual(row['error']['message'],'ancillary unavailable');self.assertTrue(r['comparison']['verified'])
    def test_actual_acquire_cursor_movement_during_ancillary_is_fatal(self):
        with self.assertRaisesRegex(ValueError,'Ancillary observation moved'):self.acquire(cursor_change=True)
if __name__=='__main__':unittest.main(verbosity=2)

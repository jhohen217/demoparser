"""Pure file fixture tests; simulated control evidence is never native proof."""
import copy,csv,importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('one_actor_admission',HERE/'admit_current_control_capture_14188_v3.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def pin(p):return {'path':str(p),'sha256':m.sha(p)}
class Admission(unittest.TestCase):
    def fixture(self,root):
        def save(n,obj):
            p=root/n;p.write_text(json.dumps(obj));return pin(p)
        collector=m.HERE.parents[2]/'tools/collect_conversion_lane_census_14188_v2.ps1'
        baselines=[('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo/gameinfo.gi','8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621'),('C:/temp/ag2-native-finalization-20260930/lookat.txt','8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7'),('C:/demoparser/lookat.txt','7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7')]
        census={'schema':'conversion-lane-read-only-census.14188.v2','build_manifest_sha256':m.MANIFEST_SHA,'occupancy_and_known_baselines_clear':True,'apps':[],'ports':[],'owner_cleanup_proved':False,'port_scope':'Local OR Remote ports 31339/31341/31402, ALL returned TCP states','baselines':[{'path':str(Path(p).resolve()),'expected_sha256':h,'observed_sha256':h,'matches':True} for p,h in baselines],'latest_all_nvidia_provider_event':{'id':153,'record_id':76139,'provider':'nvlddmkm'},'collector':{'path':str(collector.resolve()),'sha256':m.sha(collector),'native_control':False,'gpu_work':False}}
        pre=save('before.json',{**census,'observed_utc':'2026-10-01T11:00:00Z'});post=save('after.json',{**census,'observed_utc':'2026-10-01T11:10:00Z'})
        demo=root/'fixture.dem';demo.write_bytes(b'CPU-only mock recording')
        commands=[]
        for name,command in [('ready','echo AG2DEAGLE_TOKEN_fixture'),('join-team','jointeam 2 1'),('record-start','tv_record fixture'),('give-deagle','give weapon_deagle'),('select-pistol','slot2'),('record-stop','tv_stoprecord'),('normal-quit','quit')]:
            raw=root/(name+'.txt');raw.write_text('CPU mock response');commands.append({'name':name,'command':command,'raw':str(raw),'raw_sha256':m.sha(raw)})
        exe=Path('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/bin/win64/cs2.exe')
        result=save('original.json',{'schema':'current14188-deagle-control.v1','native_validation':'pending','status':'captured_pending_sourcetv_qualification','ownership_ready':True,'normal_quit_sent':True,'exit_code':0,'owned_pid_absent':True,'all_cs2_absent':True,'port_clear':True,'owned_pid':123,'port':31402,'exe':str(exe),'exe_sha256':m.sha(exe),'argv':[str(exe),'-netconport','31402'],'started_utc':'2026-10-01T11:01:00Z','creation_utc':'2026-10-01T11:01:01Z','finished_utc':'2026-10-01T11:09:00Z','launch_token':'fixture','host_after':{'processes':[],'listeners':[]},'commands':commands,'demo':{**pin(demo),'size':demo.stat().st_size}})
        actor={'index':298,'controller_index':15,'name':'CPU Fixture','model':'agents/models/tm_phoenix/tm_phoenix.vmdl','model_resource_id':14379379687539722497,'recorded_pawn_handle':(973<<14)|298,'recorded_controller_handle':(31<<14)|15,'native_handle_namespace':'fresh typed runtime readback required'}
        active={'public_ticks':[20,21,22],'recorded_active_handle':(34<<14)|480,'recorded_weapon_entity':480,'designer':'weapon_deagle','subclass_id':628863847,'expected_live_item_definition':1,'allowed_live_item_definitions':[1],'weapon_model':'weapons/models/deagle/weapon_pist_deagle.vmdl','recorded_model_resource_id':123456}
        entities=[{'entity_id':298,'class_id':45,'serial':973},{'entity_id':15,'class_id':44,'serial':31},{'entity_id':480,'class_id':88,'serial':34}]
        pose=root/'pose.csv'
        with pose.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=['tick','active_weapon_handle']);w.writeheader();w.writerows({'tick':t,'active_weapon_handle':active['recorded_active_handle']} for t in active['public_ticks'])
        query=save('queries.json',{'queries':[{'tick':t,**z,'field_paths':[]} for t in active['public_ticks'] for z in entities]})
        rows=[]
        fields=[(298,'CCSPlayerPawn.m_hController',f"U32({actor['recorded_controller_handle']})"),(15,'CCSPlayerController.m_hPlayerPawn',f"U32({actor['recorded_pawn_handle']})"),(298,'CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon',f"U32({active['recorded_active_handle']})"),(480,'CDEagle.m_hOuter',f"U32({active['recorded_active_handle']})"),(480,'CDEagle.m_hOwnerEntity',f"U32({actor['recorded_pawn_handle']})"),(480,'CDEagle.m_nSubclassID','U32(628863847)'),(15,'CCSPlayerController.m_iszPlayerName','String("CPU Fixture")'),(298,'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel','U64(14379379687539722497)'),(480,'CDEagle.CBodyComponentBaseAnimGraph.m_hModel','U64(123456)')]
        for t in active['public_ticks']:
            for n,(i,label,val) in enumerate(fields):
                z=next(e for e in entities if e['entity_id']==i);rows.append({'tick':t,**z,'field_name':label,'field_path':[n],'value':val})
        stdout=save('resident.json',rows);producer=m.HERE.parents[2]/'target/release/audit-entity-fields.exe'
        invocation=save('invocation.json',{'executable':str(producer),'argv_tail':[str(demo),query['path']],'return_code':0,'stdout_bytes':Path(stdout['path']).stat().st_size})
        q={'schema':'current-one-actor-sourceTV-control.14188.v1','pass':True,'status':'recorded_control_qualified_pending_live_playback','qualifier':pin(m.QUALIFIER),'generator':{**pin(m.GENERATOR),'schema':'current14188-deagle-control.v1'},'original_result':result,'demo':pin(demo),'inputs':[pin(m.ITEM_PROOF)],'host_fences':{'preflight':pre,'closed_postrun':post},'current_build_manifest':pin(m.MANIFEST),'recorded_actor':actor,'active_control':active,'pose_csv':pin(pose),'recorded_entities':entities,'resident_export':{'producer':pin(producer),'query':query,'stdout':stdout,'invocation_receipt':invocation}}
        return q,demo
    def run_case(self,change=lambda q:None):
        with tempfile.TemporaryDirectory(prefix='deagle-admit-cpu-',dir=str(m.HERE.parents[2]/'.scratch')) as d:
            root=Path(d);q,demo=self.fixture(root);change(q);proof=root/'qualification.json';proof.write_text(json.dumps(q));return m.admit(proof,m.sha(proof),demo,m.sha(demo))
    def test_explicit_mock_one_actor_success_is_not_native_acceptance(self):self.assertEqual(self.run_case()['recorded_actor']['index'],298)
    def test_wrong_model_item_generation_or_namespace_refuses(self):
        for where,key,value in [('recorded_actor','model','agents/models/ctm_sas/ctm_sas.vmdl'),('active_control','expected_live_item_definition',146),('recorded_actor','recorded_pawn_handle',(974<<14)|298),('recorded_actor','native_handle_namespace','native15')]:
            with self.subTest(key=key),self.assertRaises(ValueError):self.run_case(lambda q:q[where].update({key:value}))
    def test_substituted_baseline_and_owned_cleanup_claim_refuses(self):
        for key,value in [('owner_cleanup_proved',True),('apps',[{'pid':1}]),('baselines',[])]:
            def change(q):
                p=Path(q['host_fences']['closed_postrun']['path']);r=json.loads(p.read_text());r[key]=value;p.write_text(json.dumps(r));q['host_fences']['closed_postrun']=pin(p)
            with self.subTest(key=key),self.assertRaises(ValueError):self.run_case(change)
    def test_resident_owner_conflict_or_failed_invocation_refuses(self):
        def conflict(q):
            p=Path(q['resident_export']['stdout']['path']);r=json.loads(p.read_text());r.append({**r[4],'value':'U32(1)'});p.write_text(json.dumps(r));q['resident_export']['stdout']=pin(p)
            ip=Path(q['resident_export']['invocation_receipt']['path']);receipt=json.loads(ip.read_text());receipt['stdout_bytes']=p.stat().st_size;ip.write_text(json.dumps(receipt));q['resident_export']['invocation_receipt']=pin(ip)
        with self.assertRaises(ValueError):self.run_case(conflict)
    def test_actual_three_closed_corpus_controls_still_admit(self):
        for folder,name in [('c4-current-control-v1','closed-current-b-c4-proof.json'),('push-current-control-v2','closed-current-control-proof.json'),('ursus-current-control-v2','closed-current-control-proof.json')]:
            p=HERE/folder/name;q=json.loads(p.read_text());self.assertEqual(m.admit(p,m.sha(p),Path(q['demo']['path']),q['demo']['sha256']),q)
if __name__=='__main__':unittest.main(verbosity=2)

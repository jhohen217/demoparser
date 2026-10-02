import importlib.util,sys,tempfile,json,copy,unittest,ast,types,hashlib
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('optional_admission',HERE/'run_corrected_combined_exact_pose_14188_v2.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
class Tests(unittest.TestCase):
    def binding(self,p,candidate):
        return {'schema':'corrected-combined-noimage-run.14188.v4','closed':True,'post_host_clear':True,'owned_exit_code':0,'full_playback':{'pass':True},'pins':{str(candidate):'A'*64},'snapshots':[{'tick':t,'checks':{'pass':True}} for t in [145,146,1315,1316,1317,1549,1548,1549,1550]],'checkpoints':[{'readbacks':[t,t]} for t in [600,2000,5200,3900,7750]]}
    def test_actual_binding_closed_candidate_and_all9_all5_guard(self):
        with tempfile.TemporaryDirectory(prefix='pose-admission-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            tmp=Path(tmp);candidate=tmp/'final.dem';p=tmp/'binding.json';r=self.binding(p,candidate);m.write(p,r);self.assertEqual(m.admit_binding(p,m.sha(p),candidate,'A'*64),r)
            for key in ['closed','post_host_clear','owned_exit_code','full_playback','candidate','snapshots','checkpoints']:
                x=copy.deepcopy(r)
                if key in ('closed','post_host_clear'):x[key]=False
                elif key=='owned_exit_code':x[key]=1
                elif key=='full_playback':x[key]['pass']=False
                elif key=='candidate':x['pins']={}
                elif key=='snapshots':x[key].pop()
                elif key=='checkpoints':x[key][0]['readbacks']=[601,601]
                q=tmp/(key+'.json');m.write(q,x)
                with self.assertRaises(ValueError):m.admit_binding(q,m.sha(q),candidate,'A'*64)
    def test_actual_binding_receipt_wrongpin_rejected(self):
        with tempfile.TemporaryDirectory(prefix='pose-admission-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            p=Path(tmp)/'binding.json';m.write(p,{})
            with self.assertRaisesRegex(ValueError,'SHA'):m.admit_binding(p,'0'*64,Path(tmp)/'final.dem','A'*64)
    def test_actual_old_binding_schema_rejected(self):
        with tempfile.TemporaryDirectory(prefix='pose-schema-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            p=Path(tmp)/'binding.json';candidate=Path(tmp)/'final.dem';r=self.binding(p,candidate);r['schema']='corrected-combined-noimage-run.14188.v3';m.write(p,r)
            with self.assertRaisesRegex(ValueError,'V4 contract'):m.admit_binding(p,m.sha(p),candidate,'A'*64)
    def test_actual_typed_observer_and_hud_changes_rejected(self):
        r={'observer_target_is_census_target':True,'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3}}},'target':{'HUD_match_measured':True}}
        m.admit_observer(r)
        for key in ['target','mode','HUD']:
            bad=copy.deepcopy(r)
            if key=='target':bad['observer_target_is_census_target']=False
            elif key=='mode':bad['observer_camera']['local_current_pawn']['observer']['mode_u8']=2
            else:bad['target']['HUD_match_measured']=False
            with self.assertRaisesRegex(ValueError,'chase target/HUD'):m.admit_observer(bad)
    def test_actual_all7_function_refuses_changed_installed_or_snapshot(self):
        with tempfile.TemporaryDirectory(prefix='pose-images-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            tmp=Path(tmp);source=tmp/'source.bin';copyfile=tmp/'copy.bin';source.write_bytes(b'exact fixture');copyfile.write_bytes(b'exact fixture');h=m.sha(source);p=tmp/'manifest.json';m.write(p,{'current_build':'1.41.8.8/2000922/rev11064488','files':[{'source':str(source),'snapshot':str(copyfile),'sha256':h} for _ in range(7)]});pins={'installed_all7_manifest':{'path':str(p),'sha256':m.sha(p)}}
            with patch.object(m.pose,'verify_static',return_value=pins):
                self.assertTrue(m.pose.verify_installed_all7()['installed_all7_verified']);source.write_bytes(b'changed installed fixture')
                with self.assertRaisesRegex(ValueError,'Installed current image changed'):m.pose.verify_installed_all7()
                source.write_bytes(b'exact fixture');copyfile.write_bytes(b'changed snapshot fixture')
                with self.assertRaisesRegex(ValueError,'Installed current image changed'):m.pose.verify_installed_all7()
    def test_actual_guard_ast_blocks_launch_and_inject_before_original_backend(self):
        tree=ast.parse(Path(m.pose.__file__).read_text());load=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='load_helper')
        for name in ['launch','inject']:
            node=next(n for n in load.body if isinstance(n,ast.FunctionDef) and n.name==name);calls=[]
            def refuse():calls.append('images');raise ValueError('fixture wrong image')
            ns={'verify_installed_all7':refuse,'original_launch':lambda a:calls.append('native launch'),'original_inject':lambda a:calls.append('native inject')};exec(compile(ast.Module(body=[node],type_ignores=[]),str(m.pose.__file__),'exec'),ns)
            with self.assertRaisesRegex(ValueError,'wrong image'):ns[name](object())
            self.assertEqual(calls,['images'])
    def test_actual_batch_stability_normalizes_frames_only(self):
        a={'observer_target_is_census_target':True,'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3}}},'target':{'HUD_match_measured':True},'comparison':{'verified':True},'after':{'player_pawns':[{'pawn':{'index':i,'handle':32768+i}} for i in m.simple.ROSTER]},'raw_clock_bracket':[{'pointer':1,'client_time':1.5,'client_tick':113773,'client_frame':100}]};b=copy.deepcopy(a);b['raw_clock_bracket'][0]['client_frame']=200;m.join_readbacks(a,b)
        for key in ['pointer','client_time','client_tick']:
            c=copy.deepcopy(b);c['raw_clock_bracket'][0][key]+=1
            with self.assertRaisesRegex(ValueError,'cursor changed'):m.join_readbacks(a,c)
        b['after']['player_pawns'][0]['pawn']['handle']+=32768
        with self.assertRaisesRegex(ValueError,'Body identity'):m.join_readbacks(a,b)
if __name__=='__main__':unittest.main(verbosity=2)

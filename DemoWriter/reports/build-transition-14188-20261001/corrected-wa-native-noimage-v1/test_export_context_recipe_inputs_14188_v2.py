import copy,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('candidate_export_v2',HERE/'export_context_recipe_inputs_14188_v2.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
EVENTS=HERE.parent/'candidate-Epartial-recipe-export-cpu-v2/candidate-entity-events.json'

class Tests(unittest.TestCase):
    def test_actual_Epartial_preserves_exact_V28_same_generation_bootstrap(self):
        events=json.loads(EVENTS.read_text());identities=json.loads(m.recipes.wire.PROOF.read_text())['identities'];r=m.candidate_generations(events,identities)
        self.assertEqual(r['143']['source_full_handle'],13877391);self.assertEqual(r['298']['source_full_handle'],15941930);self.assertEqual([x['tick'] for x in r['143']['ordinary_creates']],[0,1])
    def test_changed_serial_class_tick_checkpoint_order_extra_create_or_delete_refuse(self):
        original=json.loads(EVENTS.read_text());identities=json.loads(m.recipes.wire.PROOF.read_text())['identities']
        for mode in ('serial','class','tick','checkpoint','order','extra','delete'):
            events=copy.deepcopy(original);row=next(x for x in events if x.get('entity')==143 and x.get('checkpoint') is False and x.get('tick')==1)
            if mode=='serial':row['serial']+=1
            if mode=='class':row['class_name']='CWeaponM4A1'
            if mode=='tick':row['tick']=2
            if mode=='checkpoint':row['checkpoint']=True
            if mode=='order':events.remove(row);events.insert(0,row)
            if mode=='extra':events.append(dict(row,tick=200))
            if mode=='delete':events.append(dict(row,kind='delete',tick=300))
            with self.subTest(mode=mode),self.assertRaises(ValueError):m.candidate_generations(events,identities)
    def test_original_single_create_is_not_silently_relabeled_converted_bootstrap(self):
        proof=json.loads(m.recipes.wire.PROOF.read_text());events=json.loads(Path(proof['events']['path']).read_text())
        with self.assertRaisesRegex(ValueError,'bootstrap'):m.candidate_generations(events,proof['identities'])
    def test_exporter_failure_retains_exact_raw_reply_and_failed_receipt(self):
        with tempfile.TemporaryDirectory(prefix='recipe-export-cpu-',dir=m.ROOT/'.scratch') as d:
            d=Path(d);candidate=d/'fixture.dem';candidate.write_bytes(b'CPU only');out=d/'out'
            with patch.object(m.subprocess,'run',return_value=types.SimpleNamespace(returncode=3,stdout=b'failed exporter raw',stderr=b'failure explanation')) as invoked,self.assertRaisesRegex(ValueError,'CPU exporter failed'):
                m.export(candidate,m.sha(candidate),out)
            self.assertEqual(invoked.call_count,1);self.assertEqual((out/'candidate-events.stdout.log').read_bytes(),b'failed exporter raw');r=json.loads((out/'export-receipt.json').read_text());self.assertFalse(r['complete']);self.assertFalse(r['native_launched']);self.assertEqual(r['commands'][0]['returncode'],3);self.assertIn('failure',r)
    def test_candidate_mutation_between_export_brackets_refuses_and_keeps_raw(self):
        with tempfile.TemporaryDirectory(prefix='recipe-export-cpu-',dir=m.ROOT/'.scratch') as d:
            d=Path(d);candidate=d/'fixture.dem';candidate.write_bytes(b'CPU only');out=d/'out';h=m.sha(candidate)
            def invoke(argv,**kwargs):candidate.write_bytes(b'changed CPU fixture');return types.SimpleNamespace(returncode=0,stdout=EVENTS.read_bytes(),stderr=b'')
            with patch.object(m.subprocess,'run',side_effect=invoke),self.assertRaisesRegex(ValueError,'changed during export'):m.export(candidate,h,out)
            self.assertTrue((out/'candidate-entity-events.json').exists());self.assertFalse(json.loads((out/'export-receipt.json').read_text())['complete'])
    def test_wrong_candidate_sha_existing_output_or_dependency_reject_before_export(self):
        for mode in ('sha','output','dependency'):
            with tempfile.TemporaryDirectory(prefix='recipe-export-cpu-',dir=m.ROOT/'.scratch') as d:
                d=Path(d);candidate=d/'fixture.dem';candidate.write_bytes(b'CPU only');out=d/'out'
                if mode=='output':out.mkdir()
                deps=m.DEPENDENCIES if mode!='dependency' else {next(iter(m.DEPENDENCIES)):'0'*64}
                with patch.object(m,'DEPENDENCIES',deps),patch.object(m.subprocess,'run') as invoked,self.assertRaises(ValueError):m.export(candidate,'0'*64 if mode=='sha' else m.sha(candidate),out)
                invoked.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)

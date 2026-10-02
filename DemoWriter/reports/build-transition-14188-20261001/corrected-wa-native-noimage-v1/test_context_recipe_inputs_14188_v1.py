"""CPU-only actual manifest/CSV validation; stub demo hashes identify fixtures."""
import copy,csv,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import context_recipe_inputs_14188_v1 as m
class Tests(unittest.TestCase):
    def fixture(self):
        temp=tempfile.TemporaryDirectory(prefix='context-source-cpu-',dir=HERE.parents[2]/'.scratch');d=Path(temp.name)
        candidate=d/'final.dem';candidate.write_bytes(b'CPU final demo fixture');original=d/'old.dem';original.write_bytes(b'CPU original demo fixture');writer=d/'writer.exe';writer.write_bytes(b'CPU writer fixture')
        r={'schema':'context-recipe-inputs.14188.v1','candidate':str(candidate),'candidate_sha256':m.matcher.sha(candidate).upper(),'actors':{}}
        for index in [143,298]:
            r['actors'][str(index)]={}
            for label,demo in [('candidate_source_graft',candidate),('original_source',original)]:
                cp=d/f'{index}-{label}.csv';mp=cp.with_suffix('.json');fields=['tick','slot','payload_len','topology_hex']+[f'b{i}' for i in range(32)]
                with cp.open('w',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerow({'tick':145,'slot':0,'payload_len':32,'topology_hex':'aa',**{f'b{i}':0 for i in range(32)}})
                h=32768+index;manifest={'schema':'numeric-recipe-csv-provenance.v1','source_full_handle':h,'source_entity':index,'sources':[{'path':str(p),'sha256':m.matcher.sha(p)} for p in [cp,writer,demo]],'csv_origin':{'command':[str(writer),'pose',str(demo),'--entity',str(index),'--from','0','--to','10000000','--output',str(cp)]},'declared_export_interval':[0,10000000],'rows':1,'actual_csv_tick_range':[145,145]};mp.write_text(json.dumps(manifest))
                r['actors'][str(index)][label]={'csv':str(cp),'csv_sha256':m.matcher.sha(cp).upper(),'manifest':str(mp),'manifest_sha256':m.matcher.sha(mp).upper(),'source_full_handle':h}
        path=d/'inputs.json';path.write_text(json.dumps(r));return temp,d,path,candidate,original,r
    def test_actual_parser_keeps_source_namespace_separate_from_runtime(self):
        temp,d,p,c,o,r=self.fixture()
        try:
            with patch.object(m,'ORIGINAL',m.matcher.sha(o).upper()):report,ix,pins=m.admit(p,c,m.matcher.sha(c).upper())
            self.assertEqual(set(ix),{143,298});self.assertEqual(next(iter(ix[143]['candidate_source_graft'].values())),[145]);self.assertIn(str(c),pins)
        finally:temp.cleanup()
    def test_wrong_candidate_original_source_generation_or_namespace_rejects(self):
        for mode in ('candidate','original','generation','namespace'):
            temp,d,p,c,o,r=self.fixture()
            try:
                if mode=='candidate':r['candidate_sha256']='0'*64
                if mode=='generation':r['actors']['143']['candidate_source_graft']['source_full_handle']+=32768
                if mode=='namespace':r['actors']['143']['runtime_alias']=r['actors']['143'].pop('original_source')
                p.write_text(json.dumps(r));old='0'*64 if mode=='original' else m.matcher.sha(o).upper()
                with self.subTest(mode=mode),patch.object(m,'ORIGINAL',old),self.assertRaises(ValueError):m.admit(p,c,m.matcher.sha(c).upper())
            finally:temp.cleanup()
    def test_source_input_changed_after_manifest_rejects(self):
        temp,d,p,c,o,r=self.fixture()
        try:
            Path(r['actors']['143']['candidate_source_graft']['csv']).write_bytes(b'changed')
            with patch.object(m,'ORIGINAL',m.matcher.sha(o).upper()),self.assertRaisesRegex(ValueError,'SHA'):m.admit(p,c,m.matcher.sha(c).upper())
        finally:temp.cleanup()
    def test_limited_export_not_admitted_even_matching_hashes(self):
        temp,d,p,c,o,r=self.fixture()
        try:
            row=r['actors']['143']['candidate_source_graft'];mp=Path(row['manifest']);manifest=json.loads(mp.read_text());manifest['declared_export_interval']=[144,146];mp.write_text(json.dumps(manifest));row['manifest_sha256']=m.matcher.sha(mp).upper();p.write_text(json.dumps(r))
            with patch.object(m,'ORIGINAL',m.matcher.sha(o).upper()),self.assertRaisesRegex(ValueError,'limited'):m.admit(p,c,m.matcher.sha(c).upper())
        finally:temp.cleanup()
if __name__=='__main__':unittest.main(verbosity=2)

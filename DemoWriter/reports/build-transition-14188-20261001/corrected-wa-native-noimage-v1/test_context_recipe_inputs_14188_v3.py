"""Real source full handles + independently exported create-event proof, CPU."""
import json,sys,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import context_recipe_inputs_14188_v3 as m
import test_context_recipe_inputs_14188_v2 as prior

class Tests(unittest.TestCase):
    def fixture(self):
        temp,d,p,c,r=prior.Tests().fixture();r['schema']='context-recipe-inputs.14188.v3'
        for index,serial in [(143,847),(298,973)]:
            fields={'source_namespace':'source_demo_wire14','source_index_bits':14,'source_entity':index,'source_serial':serial,'source_full_handle':(serial<<14)|index,'source_identity_proof':str(m.wire.PROOF),'source_identity_proof_sha256':m.wire.PROOF_SHA}
            for label,row in r['actors'][str(index)].items():
                row.update(fields)
                if label=='candidate_source_graft':
                    mp=Path(row['manifest']);doc=json.loads(mp.read_text());doc.update(fields,schema='numeric-source-wire14-recipe-csv-provenance.v1');mp.write_text(json.dumps(doc));row['manifest_sha256']=m.matcher.sha(mp).upper()
        p.write_text(json.dumps(r));return temp,d,p,c,r
    def test_actual_source14_handles_serials_are_retained_and_not_native15(self):
        temp,d,p,c,r=self.fixture()
        try:
            out,ix,pins=m.admit(p,c,m.matcher.sha(c).upper())
            self.assertEqual(out['actors']['143']['candidate_source_graft']['source_full_handle'],13877391);self.assertEqual(out['actors']['298']['candidate_source_graft']['source_full_handle'],15941930);self.assertTrue(ix[143]['candidate_source_graft']);self.assertIsNone(ix[298]['original_source']);self.assertIn(str(m.wire.PROOF),pins)
            self.assertNotEqual(13877391&0x7fff,143);self.assertEqual(13877391&0x3fff,143)
        finally:temp.cleanup()
    def test_native_namespace_bits_serial_stripping_and_bad_fullhandles_refuse(self):
        for mode in ('native','bits15','fabricated_native','stripped','serial','bool','index','proof'):
            temp,d,p,c,r=self.fixture()
            try:
                row=r['actors']['143']['candidate_source_graft']
                if mode=='native':row['source_namespace']='native_runtime15'
                if mode=='bits15':row['source_index_bits']=15
                if mode=='fabricated_native':row['source_full_handle']=(847<<15)|143
                if mode=='stripped':row.update(source_full_handle=143,source_serial=0)
                if mode=='serial':row['source_serial']+=1
                if mode=='bool':row['source_serial']=True
                if mode=='index':row['source_entity']=298
                if mode=='proof':row['source_identity_proof_sha256']='0'*64
                p.write_text(json.dumps(r))
                with self.subTest(mode=mode),self.assertRaises(ValueError):m.admit(p,c,m.matcher.sha(c).upper())
            finally:temp.cleanup()
    def test_manifest_identity_and_source_generation_cannot_differ(self):
        temp,d,p,c,r=self.fixture()
        try:
            row=r['actors']['143']['candidate_source_graft'];mp=Path(row['manifest']);doc=json.loads(mp.read_text());doc['source_full_handle']+=16384;mp.write_text(json.dumps(doc));row['manifest_sha256']=m.matcher.sha(mp).upper();p.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError,'CSV source identity'):m.admit(p,c,m.matcher.sha(c).upper())
        finally:temp.cleanup()
    def test_old_generic_native15_matcher_is_unchanged_and_refuses_wire14_manifest(self):
        temp,d,p,c,r=self.fixture()
        try:
            row=r['actors']['143']['candidate_source_graft'];mp=Path(row['manifest']);doc=json.loads(mp.read_text());doc['schema']='numeric-recipe-csv-provenance.v1';mp.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError,'source entity mismatch'):m.matcher.load_index(Path(row['csv']),mp,13877391)
        finally:temp.cleanup()
    def test_candidate_still_requires_nonempty_whole_export(self):
        for mode in ('absent','limited','wrong_demo'):
            temp,d,p,c,r=self.fixture()
            try:
                row=r['actors']['143']['candidate_source_graft']
                if mode=='absent':row['namespace']='absent_original_AG2'
                else:
                    mp=Path(row['manifest']);doc=json.loads(mp.read_text())
                    if mode=='limited':doc['declared_export_interval']=[144,145]
                    if mode=='wrong_demo':doc['csv_origin']['command'][2]=str(d/'nonexistent.dem')
                    mp.write_text(json.dumps(doc));row['manifest_sha256']=m.matcher.sha(mp).upper()
                p.write_text(json.dumps(r))
                with self.subTest(mode=mode),self.assertRaises(ValueError):m.admit(p,c,m.matcher.sha(c).upper())
            finally:temp.cleanup()
    def test_reused_source_generation_is_not_admitted_as_same_index(self):
        temp,d,p,c,r=self.fixture()
        try:
            row=r['actors']['143']['original_source'];proof=json.loads(m.wire.PROOF.read_text());events=json.loads(Path(proof['events']['path']).read_text());events.append(dict(proof['identities']['143']['ordinary_create'],tick=200,serial=848));ep=d/'events.json';ep.write_text(json.dumps(events));proof['events'].update(path=str(ep),sha256=m.matcher.sha(ep).upper(),bytes=ep.stat().st_size);bp=d/'proof.json';bp.write_text(json.dumps(proof));row.update(source_identity_proof=str(bp),source_identity_proof_sha256=m.matcher.sha(bp).upper())
            with patch.object(m.wire,'PROOF',bp),patch.object(m.wire,'PROOF_SHA',row['source_identity_proof_sha256']),self.assertRaisesRegex(ValueError,'reused/ambiguous'):m.wire.identity(row,143)
        finally:temp.cleanup()

if __name__=='__main__':unittest.main(verbosity=2)

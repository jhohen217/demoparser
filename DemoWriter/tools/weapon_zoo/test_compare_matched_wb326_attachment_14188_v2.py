"""Actual candidate recovery/reproduction; pure CPU and immutable artifacts."""
import importlib.util,pathlib,unittest
from unittest.mock import patch
P=pathlib.Path(__file__).with_name('compare_matched_wb326_attachment_14188_v2.py')
S=importlib.util.spec_from_file_location('actual_matched_compare_v2',P)
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)

class CandidateRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory=M.ROOT/'.scratch/cumulative-wb326-candidate-attachment-root'
        cls.plan=M.ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/cumulative-new-wb326-candidate-root-plan-v2.json'
        cls.receipt_sha='32CBBB23EAE37465DCB24CBE05C0FA872C1E37FE7AFF91CD00E429CEEAD54F78'
        cls.addendum=cls.directory/'closure-addendum-v1.json'
        cls.addendum_sha='71C92A5DCA9F722A025FAA97BB8E1F3154F0DF6AA395F46048D447BEA1BBEDF8'

    def load(self):
        return M.load_run(self.directory,self.plan,self.receipt_sha,1549,326,M.metric.models(M.MODEL),self.addendum,self.addendum_sha)

    def test_actual_two_groups_reproduce_and_keep_original_failed_close(self):
        rows,names,pins,closure=self.load()
        self.assertEqual(len(rows),2);self.assertEqual(len(names),94)
        self.assertEqual(sum(p['path'].endswith('.jsonl') and 'archived' not in p['path'] for p in pins),14)
        self.assertFalse(closure['original_closed']);self.assertTrue(closure['recovered_closed'])
        self.assertEqual(M.sha(self.directory/'attachment-validation-receipt.json'),self.receipt_sha)
        self.assertEqual(next(w for k,w in rows[0]['weapons'].items() if k[3]==42)['valid_mask_words_u32'],[3])

    def test_candidate_cannot_recover_without_explicit_addendum(self):
        with self.assertRaisesRegex(ValueError,'Normally closed'):
            M.load_run(self.directory,self.plan,self.receipt_sha,1549,326,M.metric.models(M.MODEL))

    def test_candidate_foreign_census_or_protocol_refuses(self):
        original=M.read
        for field,value in [('post_host_census_sha256','0'*64),('original_owned_exit_code',3221225477)]:
            def altered(path):
                x=original(path)
                if pathlib.Path(path)==self.addendum:x[field]=value
                return x
            with patch.object(M,'read',altered),self.assertRaises(ValueError):self.load()

if __name__=='__main__':unittest.main()

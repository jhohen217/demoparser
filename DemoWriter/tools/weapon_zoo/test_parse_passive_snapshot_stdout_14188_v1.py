import json, unittest
from pathlib import Path
from .parse_passive_snapshot_stdout_14188_v1 import parse_snapshot_stdout

ROOT=Path(__file__).resolve().parents[2]
FIXTURE=ROOT/'.scratch/final-14188-awp-attachment15-root/Awp326Direct1549-r0-body-before-invocation.json'

class SnapshotStdoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.invocation=json.loads(FIXTURE.read_text(encoding='utf-8'))
        cls.stdout=cls.invocation['stdout']

    def test_actual_retained_snapshot_stdout_parses_and_matches_prefix(self):
        result=parse_snapshot_stdout(self.stdout,1549,22577478)
        self.assertEqual(result['native_server_tick'],115177)
        self.assertEqual(result['capture_id'],1790886313287)
        self.assertTrue(result['complete'])

    def test_wrong_expected_tick_or_handle_rejects(self):
        with self.assertRaisesRegex(ValueError,'disagree'):
            parse_snapshot_stdout(self.stdout,1550,22577478)
        with self.assertRaisesRegex(ValueError,'disagree'):
            parse_snapshot_stdout(self.stdout,1549,22577479)

    def test_boolean_counters_do_not_pass_as_integer_prefix_values(self):
        mutated=self.stdout.replace('"samples": 1,','"samples": true,',1)
        with self.assertRaisesRegex(ValueError,'JSON integers'):
            parse_snapshot_stdout(mutated,1549,22577478)

    def test_duplicate_prefix_json_keys_reject(self):
        prefix=self.stdout.split('\n',1)[0]
        with self.assertRaisesRegex(ValueError,'duplicate JSON key'):
            parse_snapshot_stdout(prefix+'\n{"demo_tick":1549,"demo_tick":1549}',1549,22577478)

    def test_extra_prefix_and_trailing_garbage_reject(self):
        with self.assertRaisesRegex(ValueError,'framing'):
            parse_snapshot_stdout(self.stdout.split('\n',1)[0]+'\nprogress\n{}',1549,22577478)
        with self.assertRaisesRegex(ValueError,'trailing'):
            parse_snapshot_stdout(self.stdout.rstrip()+' garbage',1549,22577478)

if __name__=='__main__': unittest.main(verbosity=2)

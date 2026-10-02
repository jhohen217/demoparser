"""Compiled preparation only; all native-zero evidence here is synthetic CPU data."""
import copy
import hashlib
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.weapon_zoo import test_awp_generated_body_batch_14188_v2 as fixture

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / '.scratch/current-slotpool-target/debug/graft-generated-body-state-v3.exe'
MAPPING = ROOT / 'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/six-donor-mapping-v1.json'
TARGET = fixture.module.CANDIDATE


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def write_new(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, allow_nan=False)
    return Path(path)


def canonical_fixture(directory):
    """Run the frozen author's real-prepare/canonical-envelope fixture unchanged."""
    captured = []
    original = fixture.zero_qualifier.qualify

    class RetainedDirectory:
        def __init__(self, **kwargs):
            self.path = directory / 'synthetic-closed-batch'
        def __enter__(self):
            self.path.mkdir()
            return str(self.path)
        def __exit__(self, *args):
            return False

    def observe(*args):
        captured.append(args)
        return original(*args)

    with patch.object(fixture.tempfile, 'TemporaryDirectory', RetainedDirectory), \
            patch.object(fixture.zero_qualifier, 'qualify', observe):
        fixture.GeneratedBodyBatchTests().test_canonical_closed_result_shape_passes_frozen_zero_qualifier()
    assert len(captured) == 1
    return captured[0]


class CompiledSystemicWriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = Path(tempfile.mkdtemp(dir=ROOT / '.scratch', prefix='systemic-body-v3-SYNTHETIC-CPU-'))
        cls.arguments = canonical_fixture(cls.directory)
        cls.mapping = json.loads(MAPPING.read_text())
        cls.prepared = cls.directory / 'prepared-40000.json'
        completed = cls.invoke(MAPPING, cls.arguments, cls.prepared)
        if completed.returncode:
            raise AssertionError(completed.stderr)
        cls.rows = json.loads(cls.prepared.read_text())['borrowed_writes']
        cls.applied_demo = cls.directory / 'SYNTHETIC-PROOF-CPU-ONLY.dem'
        cls.applied = cls.invoke(MAPPING, cls.arguments, cls.applied_demo, mode='apply')
        if cls.applied.returncode:
            raise AssertionError(cls.applied.stderr)

    @classmethod
    def invoke(cls, mapping, native_arguments, output, mode='prepare'):
        argv = [str(EXE), mode, str(TARGET), str(mapping), sha(mapping)]
        argv.extend(str(value) for value in native_arguments)
        argv.append(str(output))
        started=time.monotonic()
        done=subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, timeout=600)
        done.elapsed_seconds=time.monotonic()-started
        write_new(Path(output).with_suffix('.invocation.json'), {
            'fixture_evidence':'synthetic CPU closed-native proof; not native qualification',
            'argv':argv,'returncode':done.returncode,'elapsed_seconds':done.elapsed_seconds,
            'stdout':done.stdout,'stderr':done.stderr,'native_execution':False})
        return done

    def test_compiled_actual_six_donors_39960_plus40_restores(self):
        self.assertEqual(len(self.rows), 40000)
        keys = {(r['tick'], r['entity'], tuple(r['field_path'])) for r in self.rows}
        self.assertEqual(len(keys), 40000)
        self.assertEqual(sum(r['tick'] == 2548 for r in self.rows), 40)
        self.assertEqual(sum(1549 <= r['tick'] <= 2547 for r in self.rows), 39960)
        self.assertTrue(all(set(r) == {'tick','entity','class_id','serial','field_path','field_name','wire_bits'} for r in self.rows))
        report = json.loads(self.prepared.read_text())
        self.assertFalse(report['DEM_written'])
        self.assertFalse(report['acceptance'])
        self.assertEqual(report['internal_recipient_resets'], 0)

    def test_compiled_apply_reports_exact40000_and_preserves_original(self):
        self.assertTrue(self.applied.stdout.startswith('applied 40000 lifetime/checkpoint scoped body writes;'))
        self.assertTrue(self.applied_demo.is_file())
        self.assertGreater(self.applied_demo.stat().st_size, 0)
        self.assertNotEqual(sha(self.applied_demo), sha(TARGET))
        self.assertEqual(sha(TARGET), fixture.module.CANDIDATE_SHA)

    def reject_mapping(self, name, mutate):
        value = copy.deepcopy(self.mapping)
        mutate(value)
        path = write_new(self.directory / (name + '-mapping.json'), value)
        output = self.directory / (name + '-output.json')
        completed = self.invoke(path, self.arguments, output)
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse(output.exists())

    def test_compiled_noncontiguous_window_refused(self):
        self.reject_mapping('gap', lambda m: m['groups'][1]['mappings'][0]['ticks'][0].update(target_tick=1703))

    def test_compiled_same_index_wrong_generation_refused(self):
        def mutate(mapping):
            entity = mapping['groups'][0]['mappings'][0]['target_entity']
            for group in mapping['groups']:
                for row in group['mappings']:
                    if row['target_entity'] == entity:
                        row['target_serial'] += 1
        self.reject_mapping('generation', mutate)

    def test_compiled_loaded_session_wrong_demo_refused(self):
        result_path, _, plan_path, plan_sha, contract_path, contract_sha = self.arguments
        result = json.loads(Path(result_path).read_text())
        cleanup = result['cases'][0]['cleanup']
        session = json.loads(Path(cleanup['session_path']).read_text())
        session['demo_sha256_pin'] = 'A' * 64
        session_path = write_new(self.directory / 'wrong-demo-session.json', session)
        cleanup['session_path'] = str(session_path)
        cleanup['session_sha256'] = sha(session_path)
        changed = write_new(self.directory / 'wrong-demo-result.json', result)
        output = self.directory / 'wrong-demo-output.json'
        completed = self.invoke(MAPPING, (changed, sha(changed), plan_path, plan_sha, contract_path, contract_sha), output)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn('Closed session exact loaded candidate/config/PID/birth/token differs', completed.stderr)
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)

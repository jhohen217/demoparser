"""Focused offline tests for the weapons-only 6B runner and its root comparator (no native calls)."""
import copy
import importlib.util
import inspect
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


runner = load('test_systemic_weapon_roots_runner', 'run_systemic_body_weapon_roots_14188_v1.py')
cmp = load('test_weapon_roots_comparator', 'compare_weapon_roots_6b_vs_reference_14188_v1.py')
REFERENCE = json.loads(runner.REFERENCE_RECEIPT.read_text(encoding='utf-8-sig'))


def candidate_from_reference(shift=(0.0, 0.0, 0.0)):
    groups = []
    for m in REFERENCE['measurements']:
        g = {'schema': cmp.CANDIDATE_GROUP_SCHEMA, 'weapons': copy.deepcopy(m['weapons'])}
        for w in g['weapons']:
            r = w['root_world_3x4']
            r[3] += shift[0]; r[7] += shift[1]; r[11] += shift[2]
        groups.append(g)
    return {'measurements': groups}


class Specialization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        v1, v2, startup, _, v3 = runner.modules()
        cls.base, *_ = v3.load_base('v20')
        runner.specialize_execute_for_roots(cls.base)
        cls.source = inspect.getsource(runner.specialize_execute_for_roots)

    def test_event_guard_is_plan_driven(self):
        self.assertIn("expected_nvidia_event_record_id", self.source)
        self.assertTrue(hasattr(self.base, 'roots_only_execute_sha256'))

    def test_specialized_execute_has_no_body_callbacks_or_legacy_guard(self):
        v1, v2, startup, _, v3 = runner.modules()
        base, *_ = v3.load_base('v20')
        original = inspect.getsource(base.execute)
        self.assertIn('76139', original)  # proves the trap exists in the raw V20 text
        runner.specialize_execute_for_roots(base)  # raises if any guard is left behind


class Boundaries(unittest.TestCase):
    def test_real_sixb_boundary_retains_failure(self):
        b = runner.verify_sixb_boundary()
        self.assertFalse(b['acceptance'])
        self.assertTrue(b['gate_receipt']['closed'])
        self.assertEqual(b['world_boundary']['stowed_awp_full_handle'], 15827518)
        self.assertEqual(len(b['world_boundary']['carried_full_handles']), 5)

    def test_real_reference_baseline(self):
        r = runner.verify_reference_baseline()
        self.assertEqual(r['receipt']['measurement_count'], 2)
        self.assertGreaterEqual(r['receipt']['pins_verified'], 1)
        self.assertFalse(r['acceptance'])

    def test_owner_mismatch_rejected(self):
        tmp = Path(runner.ROOT / '.scratch')
        gate = json.loads(runner.GATE_RECEIPT.read_text(encoding='utf-8-sig'))
        world = json.loads(runner.GATE_WORLD.read_text(encoding='utf-8-sig'))
        world['process']['owner_token'] = 'n14185_owner_' + '0' * 32
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            g = Path(d) / 'g.json'; w = Path(d) / 'w.json'
            g.write_text(json.dumps(gate)); w.write_text(json.dumps(world))
            with self.assertRaises(ValueError):
                runner.verify_sixb_boundary(g, w)


class Comparator(unittest.TestCase):
    def test_reference_against_itself_is_zero(self):
        r = cmp.compare(candidate_from_reference(), REFERENCE)
        self.assertEqual(r['max_translation'], 0.0)
        self.assertLess(r['max_rotation_angle_deg'], 1e-3)
        self.assertFalse(r['acceptance'])

    def test_translation_shift_is_measured(self):
        r = cmp.compare(candidate_from_reference((3.0, 4.0, 0.0)), REFERENCE)
        self.assertAlmostEqual(r['max_translation'], 5.0, places=6)
        self.assertAlmostEqual(r['per_item']['9']['translation'], 5.0, places=6)

    def test_missing_item_rejected(self):
        c = candidate_from_reference()
        c['measurements'][0]['weapons'] = c['measurements'][0]['weapons'][:4]
        with self.assertRaises(ValueError):
            cmp.compare(c, REFERENCE)

    def test_wrong_active_role_rejected(self):
        c = candidate_from_reference()
        for w in c['measurements'][0]['weapons']:
            w['active'] = w['econ_identity']['item_definition_index'] == 9
        with self.assertRaises(ValueError):
            cmp.compare(c, REFERENCE)

    def test_no_candidate_groups_rejected(self):
        with self.assertRaises(ValueError):
            cmp.compare({'measurements': []}, REFERENCE)


class CheckOnlyExecution(unittest.TestCase):
    def test_prepare_then_check_only_regenerates_exactly_without_launch(self):
        import tempfile, uuid, contextlib, io
        S = runner.ROOT / '.scratch'
        out = S / ('weapon-roots-test-' + uuid.uuid4().hex[:12])
        manifest = runner.REPORTS / 'clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
        msha = '1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B'
        asha = 'C3E383D106D0C0D60C5C5FE234AE99424F688FC99BFBBB3DF2E83708BF57316B'
        args = dict(candidate=runner.CANDIDATE, application=S / 'systemic-body-state-198f-v1/application-receipt.json',
                    field=S / 'systemic-body-preservation-v1/report.json',
                    structure=S / 'systemic-body-structure-v1/report.json',
                    admission=S / 'systemic-body-candidate-admission-v1/admission.json')
        with tempfile.TemporaryDirectory() as d:
            schedule = Path(d) / 'schedule.json'; plan = Path(d) / 'plan.json'
            schedule.write_text(json.dumps(runner.expected_schedule(args['admission'], asha), indent=2) + chr(10))
            v1, v2, startup, _, v3 = runner.modules()
            base, verifier, *_ = runner.load_systemic_base(v1, v2, startup, v3, manifest, msha, runtime=False)
            p = runner.prepare(base, verifier, v1, v2, startup, v3, manifest, msha, out, args['candidate'],
                               runner.sha(args['candidate']), schedule, args['admission'], asha,
                               args['application'], args['field'], args['structure'])
            plan.write_text(json.dumps(p, indent=2) + chr(10))
            result = runner.execute(plan, runner.sha(plan), manifest, msha, args['candidate'], args['application'],
                                    args['field'], args['structure'], args['admission'], asha, schedule, check_only=True)
        self.assertEqual(result, {'check_only': True, 'plan_regenerates_exactly': True, 'native_execution': False})
        self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()

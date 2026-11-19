import hashlib
import json
from pathlib import Path
import unittest

from .recoil_evaluator_values_2000947_v1 import evaluate, interpolate, service


class RecoilEvaluatorTests(unittest.TestCase):
    def test_emulated_instruction_fixtures_cover_the_complete_suffix(self):
        path = Path(__file__).parents[2]/'reports/current-native-pose-2000946-20261118/RECOIL_EVALUATOR_EMULATED_FIXTURES_2000947.json'
        raw = path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest().upper(),
                         'D674F48D314533B3B6E70DB3BC7462A32FDE09CF6BD0AA695EF92F1D70343A00')
        fixture = json.loads(raw)
        self.assertFalse(fixture['native_game_capture'])
        self.assertEqual(len(fixture['rows']), 19)
        for row in fixture['rows']:
            with self.subTest(case=row['case_index']):
                tick, fraction = divmod(row['ticks'], 1)
                result = evaluate(row['angle'], row['velocity'], dict(tick=1000, fraction=0.),
                    dict(tick=1000+int(tick), fraction=fraction), doubled=row['doubled'])
                for a, b in zip(result['angle'], row['emulated_angle'], strict=True):
                    self.assertLessEqual(abs((a-b+180)%360-180), .002)

    def test_cutoff_precedes_the_optional_doubling(self):
        for doubled in (False, True):
            self.assertEqual(evaluate([.02, 0., 0.], [0., 0., 0.], dict(tick=10, fraction=0.),
                dict(tick=10, fraction=0.), doubled=doubled)['angle'], [0., 0., 0.])

    def test_future_base_time_clamps_elapsed_without_shifting_ticks(self):
        result = evaluate([1., 0., 0.], [0., 0., 0.], dict(tick=11, fraction=.5),
                          dict(tick=10, fraction=0.), doubled=False)
        self.assertEqual(result['elapsed_seconds'], 0.)
        self.assertEqual(result['sample_index'], 0)
        self.assertAlmostEqual(result['angle'][0], 1., places=6)

    def test_fraction_borrow_and_cache_cap(self):
        result = evaluate([1., 0., 0.], [0., 0., 0.], dict(tick=10, fraction=.75),
                          dict(tick=11, fraction=.25), doubled=False)
        self.assertEqual(result['elapsed_seconds'], .0078125)
        self.assertEqual(result['sample_index'], 1)
        tail = evaluate([1000., 0., 0.], [0., 0., 0.], dict(tick=0, fraction=0.),
                        dict(tick=100, fraction=.5), doubled=True)
        self.assertEqual(tail['generated_cache_samples'], 129)
        self.assertEqual(tail['sample_index'], 201)

    def test_both_service_branches_are_generated_then_added(self):
        a = dict(angle=[1., 0., 0.], velocity=[0., 0., 0.], time=dict(tick=10, fraction=0.))
        b = dict(angle=[.5, 0., 0.], time=dict(tick=10, fraction=0.))
        result = service(a, b, dict(tick=10, fraction=0.), doubled=True)
        self.assertAlmostEqual(result['angle'][0], 3., places=5)
        self.assertFalse(result['source_clock_binding_qualified'])

    def test_missing_or_invalid_time_and_scale_are_refused(self):
        for time, scale in [({}, True), (dict(tick=1, fraction=float('nan')), True),
                (dict(tick=True, fraction=0.), True), (dict(tick=1, fraction=1.), True),
                (dict(tick=1, fraction=0.), 1)]:
            with self.assertRaises(ValueError):
                evaluate([0., 0., 0.], [0., 0., 0.], dict(tick=0, fraction=0.), time, doubled=scale)
        with self.assertRaises(ValueError):
            interpolate([0., 0., 0.], [0., 0., 0.], 2.)


if __name__ == '__main__':
    unittest.main()

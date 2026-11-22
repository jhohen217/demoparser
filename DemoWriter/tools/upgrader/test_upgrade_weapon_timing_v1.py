"""Exercise the public timing route without starting a native client."""

from pathlib import Path
import subprocess
import sys
import unittest


ENTRY = Path(__file__).with_name('upgrade_demo.py')


def invoke(*args):
    return subprocess.run([sys.executable, '-B', str(ENTRY), '--weapon-timing', *args],
                          capture_output=True, text=True, timeout=30)


class PublicWeaponTiming(unittest.TestCase):
    def test_public_help(self):
        result = invoke('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        for option in ('--base-receipt', '--timing-trace', '--timing-receipt', '--body-composition',
                       '--resource-bank', '--vrf-library', '--ssg08-calibration',
                       '--economy-opening-evidence', '--armored-knife-contact-evidence',
                       '--primary-knife-attack-evidence'):
            self.assertIn(option, result.stdout)

    def test_conflicting_routes(self):
        for other in ('--external-upgrader', '--weapon-timing', '--dockcase-current-base-2000942'):
            with self.subTest(route=other):
                result = invoke(other, '--help')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Choose exactly one', result.stderr)

    def test_trace_modes_are_exclusive(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--resource-bank', 'animations')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Choose a retained --timing-trace', result.stderr)

    def test_fresh_extraction_requires_all_its_inputs(self):
        result = invoke('old.dem', '--out', 'candidate', '--resource-bank', 'animations')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Fresh extraction requires', result.stderr)

    def test_economy_opening_evidence_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--economy-opening-evidence', 'comparison.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('applied when constructing the trace', result.stderr)

    def test_ssg08_calibration_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--ssg08-calibration', 'model.json', 'clock.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('SSG 08 calibration is applied when constructing the trace', result.stderr)

    def test_armored_contact_evidence_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--armored-knife-contact-evidence', 'bayonet.json', 'push.json', 'canis.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Armored knife evidence is applied when constructing the trace', result.stderr)

    def test_primary_attack_evidence_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--primary-knife-attack-evidence', 'canis.json', 'push.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Primary knife evidence is applied when constructing the trace', result.stderr)

    def test_vrf_argument_requires_the_dll_directory(self):
        result = invoke('old.dem', '--out', 'candidate', '--resource-bank', 'animations',
                        '--exporter', 'GraphJson.dll', '--vrf-library', 'ValveResourceFormat.dll')
        self.assertEqual(result.returncode, 2)
        self.assertIn('must be the directory', result.stderr)

    def test_base_options_cannot_be_ignored(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--base-receipt', 'base.json', '--threads', '4')
        self.assertEqual(result.returncode, 2)
        self.assertIn('apply only when building a fresh base', result.stderr)

    def test_timing_resume_requires_exact_trace_and_base_inputs(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--timing-receipt', 'pilot.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('requires its --timing-trace and --base-receipt', result.stderr)


if __name__ == '__main__':
    unittest.main()

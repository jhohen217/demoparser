import subprocess
import sys
from pathlib import Path
import unittest
from .external_cs2_upgrader_v1 import normalize_r22, sha, R22_SHA, wire

SOURCE = Path('D:/_codex_migration/demo-upgrader-20261028/portable/drive-D/December24/1-000c7846-8d63-4884-9805-223186f7018d_r22.dem')


class ExternalRoute(unittest.TestCase):
    def test_public_route_help_and_route_conflict(self):
        entry = Path(__file__).with_name('upgrade_demo.py')
        proc = subprocess.run([sys.executable, str(entry), '--external-upgrader', '--help'], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('--threads', proc.stdout)
        bad = subprocess.run([sys.executable, str(entry), '--external-upgrader', '--dockcase-current-base-2000942', '--help'], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('Choose exactly one', bad.stderr)

    def test_unknown_source_cannot_use_r22_adapter(self):
        with self.assertRaisesRegex(ValueError, 'exact r22 source'):
            normalize_r22(b'not the source')

    @unittest.skipUnless(SOURCE.is_file(), 'Canonical r22 integration fixture not mounted')
    def test_real_normalization_matches_native_tested_input(self):
        original = SOURCE.read_bytes()
        self.assertEqual(sha(original), R22_SHA)
        result, report = normalize_r22(original)
        self.assertEqual(len(list(wire.frames(result))), 9126)
        self.assertEqual(report['preserved_frames'], 9125)
        self.assertEqual(report['preserved_opening_events'], 33)
        # Exact bytes supplied to the external converter before its native pass.
        self.assertEqual(sha(result), '3986BC390F2F9CC5EE169219A37607E6B1E38EE68C30315E0E32EF2F6193FD88')
        self.assertEqual(sha(SOURCE.read_bytes()), R22_SHA)


if __name__ == '__main__':
    unittest.main()

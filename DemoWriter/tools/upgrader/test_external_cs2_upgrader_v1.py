import subprocess
import sys
from pathlib import Path
import unittest
from .external_cs2_upgrader_v1 import normalize_r22, normalize_opening, needs_opening_adapter, payload, sha, R22_SHA, wire, cramjam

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

    def test_map_identity_is_separate_from_build_and_archive_path(self):
        from .external_cs2_upgrader_v1 import legacy_build, recorded_map
        for name in (b'de_mirage', b'de_nuke', b'workshop/123/test_map'):
            header = {2: 14055, 5: name, 13: 10231}
            self.assertTrue(legacy_build(header))
            self.assertEqual(recorded_map(header), name.decode())
            self.assertFalse(legacy_build(header | {13: 10232}))
        for name in (None, b'', b'../de_nuke', b'D:/maps/test', b'a\\b', b'/de_nuke'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                recorded_map({5: name})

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
        self.assertTrue(needs_opening_adapter(original))
        self.assertFalse(needs_opening_adapter(result))

    def test_r19_uses_clock_contract_without_checksum_special_case(self):
        source = SOURCE.with_name(SOURCE.name.replace('_r22.dem', '_r19.dem'))
        if not source.is_file():
            self.skipTest('Canonical r19 fixture not mounted')
        data = source.read_bytes()
        normalized, report = normalize_opening(data)
        self.assertTrue(needs_opening_adapter(data))
        self.assertFalse(needs_opening_adapter(normalized))
        self.assertEqual(report['prior_server_tick'], 9948)
        self.assertEqual(report['opening_server_tick'], 113628)
        self.assertEqual(report['preserved_opening_events'], 33)
        self.assertEqual(report['total_frames'], len(list(wire.frames(data))))

    @unittest.skipUnless(SOURCE.is_file(), 'Canonical r22 integration fixture not mounted')
    def test_changed_family_or_clock_cannot_reuse_opening_snapshot(self):
        original = SOURCE.read_bytes()
        header = next(r for r in wire.frames(original) if r[1] & ~64 == 1)
        values = {n: v for n, w, v, raw in wire.fields(payload(header))}
        for tag, message in ((13, 'tested 14055/10231 build'),
                             (15, 'exact opening clock continuity')):
            with self.subTest(tag=tag):
                changed = wire.edit_field(payload(header), tag, 0, lambda _: values[tag]+1)
                encoded = bytes(cramjam.snappy.compress_raw(changed)) if header[1] & 64 else changed
                frame = wire.encvar(header[1])+wire.encvar(header[2])+wire.encvar(len(encoded))+encoded
                damaged = original[:header[0]]+frame+original[header[0]+len(header[4]):]
                with self.assertRaisesRegex(ValueError, message):
                    normalize_opening(damaged)


if __name__ == '__main__':
    unittest.main()

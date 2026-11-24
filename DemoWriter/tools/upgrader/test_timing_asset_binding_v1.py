from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import timing_asset_binding_v1 as assets
from . import legacy_glock_timing_v1 as legacy
from . import weapon_idle_driver_v2 as driver


class TimingAssetBindingTests(unittest.TestCase):
    def setUp(self):
        vpk = str(assets.io.GAME / 'csgo/pak01_dir.vpk')
        self.old = dict(path=vpk, bytes=50, sha256='A' * 64)
        self.new = dict(path=vpk, bytes=70, sha256='B' * 64)
        self.manifest_ref = dict(path='assets.json', bytes=500, sha256='C' * 64)
        self.manifest = dict(schema='current-animation-resource-bank.v1', environment={'vpk': self.old},
                             assets={'clip': {'source': {'sha256': 'clip-hash'}}})
        self.trace = dict(
            item_catalog=dict(vpk=self.old, item_schema=dict(path='items', sha256='item-hash'),
                              compiled_models=dict(vpk=self.old, payloads=[dict(path='model', sha256='model-hash')])),
            resource_bank=dict(environment={'vpk': self.old}, manifest=self.manifest_ref, selected_resource_count=1))

    def test_unchanged_directory_uses_existing_fast_path(self):
        with patch.object(assets.io, 'pin', return_value=self.old), patch.object(assets, 'read_vpk_entry') as read:
            self.assertEqual(assets.bind_timing_assets(self.trace)['method'], 'same-directory')
            read.assert_not_called()

    def bind_changed_directory(self, clip_hash):
        refs = {self.new['path']: self.new, self.manifest_ref['path']: self.manifest_ref}
        entries = dict(items='item-hash', model='model-hash', clip=clip_hash)
        with (patch.object(assets.io, 'pin', side_effect=lambda path: refs[str(path)]),
              patch.object(assets.io, 'document', return_value=(self.manifest_ref, self.manifest)),
              patch.object(Path, 'read_bytes', return_value=b'vpk directory'),
              patch.object(assets, 'vpk_entries', return_value=(entries, 0)),
              patch.object(assets, 'read_vpk_entry', side_effect=lambda _, __, digest: (b'', {'sha256': digest}))):
            return assets.bind_timing_assets(self.trace)

    def test_changed_directory_accepts_exact_item_model_and_clip_payloads(self):
        result = self.bind_changed_directory('clip-hash')
        self.assertEqual(result['method'], 'payload-sha256')
        self.assertEqual(result['verified_payloads'], 3)
        self.assertEqual(result['installed'], self.new)

    def test_changed_clip_blocks_timing_reuse(self):
        with self.assertRaisesRegex(ValueError, 'Installed timing payload changed: clip'):
            self.bind_changed_directory('different')

    def rebind_legacy(self, *, source='old demo', idle_seconds=3.0, bank_matches=True):
        prior_proof = dict(path='prior-driver.json', sha256='C' * 64)
        new_proof = dict(path='new-driver.json', sha256='D' * 64)
        prior = dict(client={'sha256': legacy.CLIENT}, static_proof=prior_proof, minimum_idle_seconds=3.0)
        current = dict(client={'sha256': 'E' * 64}, static_proof=new_proof, minimum_idle_seconds=idle_seconds)
        proof = dict(reference=prior_proof, reference_client=prior['client'])
        trace = dict(schema='legacy-built-timing-trace.v1', source='old demo', full_coverage=True,
                     glock_burst_subshots=[], weapon_idle_driver=prior, item_catalog={'vpk': {'sha256': legacy.VPK}})
        result = dict(method='payload-sha256', installed=self.new)
        bank = SimpleNamespace(vpk_ref=self.new if bank_matches else self.old)
        with (patch.object(driver, 'driver_profile', return_value=current),
              patch.object(assets.io, 'document', return_value=(new_proof, proof)),
              patch.object(assets.io, 'pin', side_effect=lambda path: {prior_proof['path']: prior_proof,
                                                                      new_proof['path']: new_proof}[path]),
              patch.object(assets, 'bind_timing_assets', return_value=result)):
            return assets.rebind_legacy_viewmodel(trace, source, bank, 1/64)

    def test_legacy_policies_rebind_only_with_verified_source_driver_and_assets(self):
        self.assertEqual(self.rebind_legacy()['installed'], self.new)
        with self.assertRaisesRegex(ValueError, 'matching installed idle driver'):
            self.rebind_legacy(idle_seconds=2.0)
        with self.assertRaisesRegex(ValueError, 'checked legacy timing trace'):
            self.rebind_legacy(source='uncovered demo')
        with self.assertRaisesRegex(ValueError, 'identical installed timing payloads'):
            self.rebind_legacy(bank_matches=False)

    def test_archived_calibration_keeps_exporter_and_original_vpk_identity(self):
        binding = dict(original=self.old, installed=self.new)
        recorded = dict(vpk=self.old, exporter='reviewed', libraries=['reviewed'])
        bank = SimpleNamespace(vpk_ref=self.new, environment=dict(recorded, vpk=self.new))
        self.assertFalse(assets.matches_calibration_assets(recorded, bank, None))
        self.assertTrue(assets.matches_calibration_assets(recorded, bank, binding))
        self.assertFalse(assets.matches_calibration_assets(dict(recorded, exporter='different'), bank, binding))
        self.assertFalse(assets.matches_calibration_assets(dict(recorded, vpk={'sha256': 'unknown'}), bank, binding))


if __name__ == '__main__':
    unittest.main()

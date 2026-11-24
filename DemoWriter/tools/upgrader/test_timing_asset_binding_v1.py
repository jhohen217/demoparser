from pathlib import Path
import unittest
from unittest.mock import patch

from . import timing_asset_binding_v1 as assets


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


if __name__ == '__main__':
    unittest.main()

from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from . import rebind_animation_resource_bank_v1 as bank


class BankRebindTests(unittest.TestCase):
    def rebuild(self, out, installed_asset_hash):
        vpk = str(bank.io.GAME/'csgo/pak01_dir.vpk')
        library_dir = Path('D:/test-vrf')
        libraries = [dict(path=str(library_dir/name), sha256=name) for name in
                     ('ValveResourceFormat.dll', 'ValveKeyValue.dll')]
        old, current = dict(path=vpk, sha256='old-vpk'), dict(path=vpk, sha256='new-vpk')
        exporter = dict(path='exporter.dll', sha256='exporter')
        prior = dict(path='archived-bank.json', sha256='manifest')
        graph = 'animation/graphs/viewmodel/viewmodel.vnmgraph_c'
        compiled = dict(path='compiled.vnmgraph_c', sha256='graph-bytes')
        metadata = dict(path='compiled.json', sha256='graph-metadata')
        env = dict(vpk=old, exporter=exporter, libraries=libraries)
        manifest = dict(schema='current-animation-resource-bank.v1', environment=env, assets={
            graph: dict(source=dict(sha256='graph-bytes', offset=4), compiled=compiled, metadata=metadata),
        })
        actual = dict(sha256=installed_asset_hash, offset=18)
        rebound = dict(path=str(out/'bank.json'), sha256='rebound')
        records = {r['path']: r for r in (current, exporter, prior, compiled, metadata, rebound, *libraries)}
        with (patch.object(bank.io, 'document', return_value=(prior, manifest)),
              patch.object(bank.io, 'opened', side_effect=lambda p, **_: (records[str(p)], b'vpk')),
              patch.object(bank.io, 'pin', side_effect=lambda p: records[str(p)]),
              patch.object(bank, 'vpk_entries', return_value=({graph: 'entry'}, 20)),
              patch.object(bank, 'read_vpk_entry', return_value=(b'graph', actual))):
            return bank.rebind(dict(manifest=prior, environment=env, selected_resource_count=1), out)

    def test_rebinds_offsets_with_exact_installed_payload(self):
        with tempfile.TemporaryDirectory(dir=bank.io.SCRATCH) as folder:
            out = Path(folder)/'rebound'
            receipt = self.rebuild(out, 'graph-bytes')
            saved = json.loads((out/'bank.json').read_text())
            self.assertEqual(receipt['verified_payloads'], 1)
            self.assertEqual(saved['environment']['vpk'], receipt['installed'])
            self.assertEqual(next(iter(saved['assets'].values()))['source']['offset'], 18)

    def test_changed_asset_refuses_before_creating_directory(self):
        with tempfile.TemporaryDirectory(dir=bank.io.SCRATCH) as folder:
            out = Path(folder)/'rebound'
            with self.assertRaisesRegex(ValueError, 'Installed animation payload changed'):
                self.rebuild(out, 'changed-bytes')
            self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()

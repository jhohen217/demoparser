import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib
from . import weapon_model_resources_v1 as target


class Buffer(io.BytesIO):
    def fileno(self):return 7


class VpkEntryReadTests(unittest.TestCase):
    def setUp(self):
        self.meta=SimpleNamespace(st_dev=1,st_ino=2,st_size=4,st_mtime_ns=3)
        self.entry=dict(archive=0x7fff,offset=2,length=2,preload=b'A',crc=zlib.crc32(b'Acd'))
        for p in [patch.object(target.io,'ordinary_path'),patch.object(Path,'open',side_effect=lambda *a,**k:Buffer(b'abcd')),
                  patch.object(target.os,'fstat',return_value=self.meta),patch.object(Path,'stat',return_value=self.meta)]:
            p.start();self.addCleanup(p.stop)

    def test_payload_preload_and_crc_are_verified_without_extraction(self):
        raw,proof=target.read_vpk_entry(Path('pak01_dir.vpk'),0,self.entry)
        self.assertEqual(raw,b'Acd');self.assertEqual(proof['archive_bytes'],2);self.assertEqual(proof['preload_bytes'],1)

    def test_corruption_extent_and_archive_mutation_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'CRC'):
            target.read_vpk_entry(Path('pak01_dir.vpk'),0,dict(self.entry,crc=0))
        with self.assertRaisesRegex(ValueError,'extent'):
            target.read_vpk_entry(Path('pak01_dir.vpk'),0,dict(self.entry,length=3))
        with patch.object(Path,'stat',return_value=SimpleNamespace(st_dev=1,st_ino=2,st_size=4,st_mtime_ns=4)):
            with self.assertRaisesRegex(ValueError,'changed'):
                target.read_vpk_entry(Path('pak01_dir.vpk'),0,self.entry)


if __name__=='__main__':unittest.main()

import struct
import unittest
from unittest.mock import patch

from . import close_current_body_assets_v1 as assets


class InstalledSkeletonTests(unittest.TestCase):
    def with_current_archive(self, digest):
        vpk = str(assets.io.GAME/'csgo/pak01_dir.vpk')
        old, current = dict(path=vpk, sha256='old'), dict(path=vpk, sha256='installed')
        key = 'animation/skeletons/weapons/rifle.vnmskel'
        userdata = struct.pack('<II', 1, 1) + b'root\0\0\0\0\0'
        proof = dict(schema='r22-installed-secondary-skeleton-rows.v1', installed_vpk=old, total=1, identical=1,
                     rows=[dict(key=key, resource=dict(sha256='skeleton', offset=4),
                                matches_legacy=True, userdata_hex=userdata.hex())])
        with (patch.object(assets.io, 'opened', return_value=(current, b'archive')),
              patch.object(assets.io, 'pin', return_value=current),
              patch.object(assets, 'vpk_entries', return_value=({key+'_c': 'entry'}, 10)),
              patch.object(assets, 'read_vpk_entry', return_value=(b'asset', dict(sha256=digest, offset=9)))):
            return assets.installed_rows(proof), {key: userdata}

    def test_accepts_same_skeleton_after_vpk_layout_change(self):
        actual, expected = self.with_current_archive('skeleton')
        self.assertEqual(actual, expected)

    def test_rejects_changed_skeleton(self):
        with self.assertRaisesRegex(ValueError, 'Installed skeleton resource differs'):
            self.with_current_archive('changed')


if __name__ == '__main__':
    unittest.main()

import hashlib
import unittest

from .native_rig_metadata_v1 import check


class RigMetadata(unittest.TestCase):
    def fixture(self):
        return dict(names=['root','hand'],parents=[-1,0],
                    bone_order_sha256=hashlib.sha256(b'0\troot\t-1\n1\thand\t0\n').hexdigest().upper())

    def test_exact_names_and_parents_match_live_order_hash(self):
        self.assertEqual(check(self.fixture())['parents'],[-1,0])

    def test_same_names_with_another_parent_are_refused(self):
        model=self.fixture();model['parents'][1]=-1
        with self.assertRaises(ValueError):check(model)


if __name__=='__main__':unittest.main()

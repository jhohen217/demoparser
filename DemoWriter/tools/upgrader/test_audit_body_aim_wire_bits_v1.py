import unittest
from .audit_body_aim_wire_bits_v1 import digest_lines


class WireAuditTests(unittest.TestCase):
    def digest(self,text):return digest_lines(text.splitlines(),pawn=302,first=10,last=20)

    def test_only_declared_pawn_interval_and_paths_are_excluded(self):
        base='tick 10\nentity 302 version I32(2) path [9, 35] bits 00\nentity 303 version I32(2) path [9, 35] bits 00\n'
        changed=base.replace('entity 302 version I32(2)','entity 302 version I32(65538)')
        self.assertEqual(self.digest(base),self.digest(changed))
        self.assertNotEqual(self.digest(base),self.digest(base.replace('entity 303 version I32(2)','entity 303 version I32(65538)')))
        self.assertNotEqual(self.digest(base),self.digest(base.replace('tick 10','tick 9')))

    def test_duplicate_write_order_and_raw_bits_are_preserved(self):
        a='tick 10\nentity 302 slot U32(1) path [9, 34] bits 01\nentity 302 slot U32(2) path [9, 34] bits 02\n'
        b='tick 10\nentity 302 slot U32(2) path [9, 34] bits 02\nentity 302 slot U32(1) path [9, 34] bits 01\n'
        self.assertNotEqual(self.digest(a),self.digest(b))
        self.assertNotEqual(self.digest(a),self.digest(a.replace('bits 01','bits 11')))


if __name__=='__main__':unittest.main()

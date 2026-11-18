import unittest
from .audit_body_aim_wire_bits_v1 import digest_lines


class WireAuditTests(unittest.TestCase):
    def test_exact_model_exclusion_keeps_body_inputs_and_other_ticks(self):
        key=(519,421,'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel',(9,15))
        raw=('tick 519\nentity 421 '+key[2]+' U64(1) path [9,15] bits 01\n'
             'entity 421 version I32(65539) path [9,35] bits 03\n'
             'tick 520\nentity 421 '+key[2]+' U64(1) path [9,15] bits 01\n')
        digest=lambda text:digest_lines(text.splitlines(),excluded_keys=[key])
        self.assertEqual(digest(raw),digest(raw.replace('U64(1)','U64(2)',1)))
        self.assertNotEqual(digest(raw),digest(raw.replace('I32(65539)','I32(65538)')))
        self.assertNotEqual(digest(raw),digest(raw.replace('U64(1)','U64(2)')))
        with self.assertRaises(ValueError):digest(raw+raw)
        with self.assertRaises(ValueError):digest(raw.replace('tick 519','tick 518'))

    def test_exact_model_exclusion_does_not_allow_body_fields(self):
        with self.assertRaises(ValueError):
            digest_lines([],excluded_keys=[(519,421,'m_nSerializePoseRecipeVersionAG2',(9,35))])

    def test_exact_comparison_preserves_order_between_different_fields(self):
        key=(519,421,'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel',(9,15))
        start='tick 519\nentity 421 '+key[2]+' U64(1) path [9,15] bits 01\n'
        a='entity 421 version I32(65539) path [9,35] bits 03\n'
        b='entity 421 payload U32(64) path [9,33] bits 04\n'
        left=digest_lines((start+a+b).splitlines(),excluded_keys=[key])
        right=digest_lines((start+b+a).splitlines(),excluded_keys=[key])
        self.assertEqual(left['sha256'],right['sha256'])
        self.assertNotEqual(left['ordered_field_writes_sha256'],right['ordered_field_writes_sha256'])

    def test_multiple_scopes_leave_death_gaps_and_other_fields_protected(self):
        text='tick 10\nentity 302 version I32(2) path [9, 35] bits 00\nentity 177 version I32(2) path [9, 35] bits 00\nentity 177 slot U32(1) path [9, 34] bits 01\ntick 21\nentity 177 version I32(0) path [9, 35] bits 00\n'
        f=lambda s:digest_lines(s.splitlines(),targets=[(302,10,30),(177,10,20)])
        self.assertEqual(f(text),f(text.replace('I32(2)','I32(65538)')))
        self.assertNotEqual(f(text),f(text.replace('I32(0)','I32(65538)')))
        self.assertNotEqual(f(text),f(text.replace('U32(1)','U32(2)')))
        with self.assertRaises(ValueError):digest_lines(text.splitlines(),targets=[])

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

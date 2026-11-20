import struct
import unittest

from .audit_nuke_precache_dependencies_v1 import external_references


def example(*, name_offset=8):
    name = b'weapons/test.vmdl\0'
    refs = struct.pack('<IIQq', 8, 1, 0, name_offset) + name
    table = struct.pack('<4sII', b'RERL', 8, len(refs))
    header = struct.pack('<IHHII', 16+len(table)+len(refs), 12, 0, 8, 1)
    return header + table + refs


class ExternalReferencesTests(unittest.TestCase):
    def test_reads_relative_string_and_normalizes_compiled_extension(self):
        self.assertEqual(external_references(example()), {'weapons/test.vmdl_c'})

    def test_zero_blocks_are_valid(self):
        self.assertEqual(external_references(struct.pack('<IHHII', 16, 12, 0, 8, 0)), set())

    def test_rejects_pointer_outside_reference_block_even_with_appended_bytes(self):
        with self.assertRaisesRegex(ValueError, 'name offset'):
            external_references(example(name_offset=29) + b'escaped\0')

    def test_rejects_missing_terminator(self):
        with self.assertRaisesRegex(ValueError, 'reference name'):
            external_references(example()[:-1] + b'x\0')

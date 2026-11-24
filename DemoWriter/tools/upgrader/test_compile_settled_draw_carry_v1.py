import unittest

from .compile_settled_draw_carry_v1 import compile_settled_draw_carry


CONTEXT = dict(resource_index_bits=11, resource_count=1041, mask_index_bits=4, recipe_version=2)
SOURCE = bytes.fromhex('b421841382604238658ace6149')
RESULT = bytes.fromhex('d421841382604208c7ee142a4aa76501')
FIRST = bytes.fromhex('d2650100540300581900c0e6000028fc1f008088e21e0004f70020408132009a166905010200a40700')
SECOND = bytes.fromhex('d3650100540300581900c0e6000050fc1f008008e51e0008f700408002750000a2ffa6455a41800100e90100')


class SettledDrawCarryTests(unittest.TestCase):
    def test_first_and_second_ordinary_draw_recipe(self):
        expected = (
            'd2650100540300581900c0e6000028fc1f0080886223fffff70020b80700010a14ff07002042695aa415040800901e00',
            'd3650100540300581900c0e6000050fc1f0080086523fffff70040b80700021428ff070020826a5aa415041800901e00',
        )
        for age, (sample, result) in enumerate(zip((FIRST, SECOND), expected, strict=True)):
            with self.subTest(age=age):
                self.assertEqual(compile_settled_draw_carry(SOURCE, sample, CONTEXT,
                                    outgoing=283, incoming=247, phase=65535, age=age),
                                 (RESULT, bytes.fromhex(result)))

    def test_refuses_a_different_clip_or_fade_age(self):
        with self.assertRaisesRegex(ValueError, 'matching incoming samples'):
            compile_settled_draw_carry(SOURCE, FIRST, CONTEXT, outgoing=283, incoming=248, phase=65535, age=0)
        with self.assertRaisesRegex(ValueError, 'recorded upper-body fade'):
            compile_settled_draw_carry(SOURCE, SECOND, CONTEXT, outgoing=283, incoming=247, phase=65535, age=0)
        with self.assertRaisesRegex(ValueError, 'completed outgoing phase'):
            compile_settled_draw_carry(SOURCE, FIRST, CONTEXT, outgoing=283, incoming=247, phase=32768, age=0)


if __name__ == '__main__':
    unittest.main()

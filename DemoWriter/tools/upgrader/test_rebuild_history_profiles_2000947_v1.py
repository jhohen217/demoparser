import unittest

from .port.rebuild_core_history_profiles_2000947_v1 import file_stem, replace_rvas


class HistorySourceRebaseTests(unittest.TestCase):
    def test_rvas_are_replaced_once_as_whole_tokens(self):
        self.assertEqual(replace_rvas('0x1000 0x2000 0x10001', {0x1000:0x2000, 0x2000:0x3000}), '0x2000 0x3000 0x10001')

    def test_named_module_version(self):
        self.assertEqual(file_stem('body_pose_history_v2', '2000947'), 'body_pose_history_2000947_v2')


if __name__ == '__main__':
    unittest.main()

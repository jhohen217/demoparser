import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .capture_terminal_receipt_v1 import run_capture
from . import numeric_evidence_destination_2000947_v1 as large


class CaptureReceiptTests(unittest.TestCase):
    def test_hash_failure_preserves_real_child_success_and_never_retries(self):
        states, calls = [], []
        def runner(*args, **kwargs):
            calls.append(args)
            return SimpleNamespace(returncode=0, stdout='real terminal output', stderr='')
        def bad_pin(path):
            raise ValueError('report exceeds chosen bound')
        with patch('pathlib.Path.is_file', return_value=True):
            with self.assertRaises(ValueError):
                run_capture(['capture'], 'observation', {}, lambda r: states.append(copy.deepcopy(r)),
                            runner=runner, pin=bad_pin)
        self.assertEqual(len(calls), 1)
        self.assertEqual(states[1]['state'], 'capture_returned')
        self.assertEqual(states[-1]['capture_python_exit_code'], 0)
        self.assertEqual(states[-1]['stdout'], 'real terminal output')
        self.assertEqual(states[-1]['state'], 'capture_returned_metadata_failed')

    def test_nonzero_child_status_is_never_relabelled(self):
        states = []
        with patch('pathlib.Path.is_file', return_value=False):
            result = run_capture(['capture'], 'absent', {}, lambda r: states.append(copy.deepcopy(r)),
                runner=lambda *a, **k: SimpleNamespace(returncode=7, stdout='', stderr='capture failed'))
        self.assertEqual(result['capture_python_exit_code'], 7)
        self.assertFalse(result['conversion_qualified'])

    def test_existing_explicit256mib_hasher_is_used(self):
        with patch('pathlib.Path.is_file', return_value=True), patch.object(large, 'pin', return_value={'sha256': 'actual'}) as pin:
            result = run_capture(['capture'], 'large-report', {}, lambda r: None,
                runner=lambda *a, **k: SimpleNamespace(returncode=0, stdout='', stderr=''))
        pin.assert_called_once_with('large-report')
        self.assertEqual(result['observation'], {'sha256': 'actual'})


if __name__ == '__main__':
    unittest.main()

import hashlib
import io
from pathlib import Path
import unittest
from unittest.mock import patch
from . import numeric_report_io_v1 as target


class NumericReportTests(unittest.TestCase):
    def load(self,data,wrong_hash=False):
        ref=dict(path='D:/demoparser/.scratch/demo-upgrader/test.json',bytes=len(data),
                 sha256='wrong' if wrong_hash else hashlib.sha256(data).hexdigest().upper())
        with patch.object(target.io,'opened',return_value=(ref,None)) as opened, \
             patch.object(target.io,'pin',return_value=ref),patch.object(Path,'open',return_value=io.BytesIO(data)):
            result=target.document(ref['path']);self.assertEqual(opened.call_args.args[1],32*1024**2)
            return result[1]

    def test_mult_window_report_is_bounded_and_checked(self):
        self.assertEqual(self.load(b' '* (2*1024**2)+b'{"frames":0}'),dict(frames=0))
        with self.assertRaisesRegex(ValueError,'changed'):self.load(b'{}',wrong_hash=True)

    def test_duplicate_keys_and_nonfinite_measurements_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'Duplicate JSON'):self.load(b'{"x":1,"x":2}')
        with self.assertRaisesRegex(ValueError,'Nonfinite'):self.load(b'{"x":NaN}')


if __name__=='__main__':unittest.main()

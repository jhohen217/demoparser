import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from .partition_native_observation_v1 import parts


class Chunked(io.StringIO):
    def __init__(self, text, size):
        super().__init__(text)
        self.size = size
    def read(self, size=-1):
        return super().read(min(size, self.size))


class NativePartitionParserTests(unittest.TestCase):
    def parse(self, text, size=5):
        with patch.object(Path, 'open', return_value=Chunked(text, size)):
            return list(parts('unused.json'))

    def test_arbitrary_string_and_number_boundaries_preserve_every_window(self):
        window = dict(requested_tick=12345, rows=[dict(value=1.23456789e45,
                                                     quoted='a\\b"c\n\u03bb')])
        source = dict(samples=[{'requested_tick': 12345}], running_windows=[window],
                      after=-123.45678, complete=True)
        text = json.dumps(source, ensure_ascii=False)
        for size in range(1, 12):
            with self.subTest(size=size):
                actual = self.parse(text, size)
                self.assertEqual(actual[0], ('window', 0, window))
                self.assertEqual(actual[1], ('metadata', 1,
                    {k: v for k, v in source.items() if k != 'running_windows'}))

    def test_duplicates_truncation_trailing_data_and_nonfinite_values_fail(self):
        values = ['{"running_windows":[{}],"x":1,"x":2}',
                  '{"running_windows":[{}],}', '{"running_windows":[{},]}',
                  '{"running_windows":[{}]} trailing', '{"running_windows":[{}]',
                  '{"running_windows":[{}],"x":1e999}']
        for text in values:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.parse(text)


if __name__ == '__main__':
    unittest.main()

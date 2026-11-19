import ast
import hashlib
import io as streams
from pathlib import Path
import unittest
from unittest.mock import patch

from . import numeric_report_io_v3 as numeric
from .port.prepare_full_window_audits_2000947_v1 import MODULES
from .port.prepare_history_audits_2000947_v1 import substitute


class CompleteWindowEvidenceTests(unittest.TestCase):
    def test_complete_audits_change_only_capacity_and_producer_links(self):
        root=Path(__file__).parent
        for old,new in MODULES.items():
            with self.subTest(module=new):
                old_text=(root/(old+'.py')).read_text(encoding='utf8')
                new_text=(root/(new+'.py')).read_text(encoding='utf8')
                new_text=new_text.replace('from . import numeric_evidence_destination_2000947_v1 as io',
                    'from .current_capture_2000938 import destination_dockcase_v1 as io')
                reverse=substitute(new_text,{b:a for a,b in MODULES.items()})
                if old=='numeric_report_io_v2':
                    reverse=reverse.replace('at most 256 MiB','at most 64 MiB').replace('io.opened(path,256*1024**2','io.opened(path,64*1024**2')
                self.assertEqual(ast.dump(ast.parse(old_text)),ast.dump(ast.parse(reverse)))

    def read(self,raw):
        ref=dict(path='D:/numeric.json',bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest().upper())
        with patch.object(numeric.io,'opened',return_value=(ref,None)) as opened, \
             patch.object(numeric.io,'pin',return_value=ref), \
             patch.object(Path,'open',return_value=streams.BytesIO(raw)):
            value=numeric.document(ref['path'])
            opened.assert_called_once_with(ref['path'],256*1024**2,keep=False)
            return value

    def test_actual_physical_reader_accepts_the_numeric_capacity(self):
        from .current_capture_2000938 import destination_dockcase_v1 as original
        self.assertEqual(numeric.io.MAX_FILE,256*1024**2)
        self.assertEqual(original.MAX_FILE,64*1024**2)
        self.assertIs(numeric.io.document,original.document)
        old=Path(original.__file__).read_text(encoding='utf8')
        new=Path(numeric.io.__file__).read_text(encoding='utf8')
        for name in ('opened','pin'):
            def function(text):
                return next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name==name)
            self.assertEqual(ast.dump(function(old)),ast.dump(function(new)))

    def test_complete_bounded_document_is_preserved(self):
        self.assertEqual(self.read(b'{"windows":[{"label":1},{"label":2}]}')[1],
                         {'windows':[{'label':1},{'label':2}]})

    def test_duplicate_keys_remain_refused(self):
        with self.assertRaises(ValueError):self.read(b'{"label":1,"label":2}')

    def test_nonfinite_values_remain_refused(self):
        for raw in (b'{"value":NaN}',b'{"value":Infinity}',b'{"value":-Infinity}'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):self.read(raw)


if __name__=='__main__':unittest.main()

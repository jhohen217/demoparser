import importlib.util
import json
import struct
import sys
import tempfile
import shutil
import unittest
from pathlib import Path

SOURCE=Path(__file__).with_name('read_owned_evaluated_pose_cache_operands_14188_v1.py')
spec=importlib.util.spec_from_file_location('cache_operand_diagnostic_test',SOURCE)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

class Memory:
    def __init__(self,change=None):
        self.scene=0x1000;self.buffer=0x2000;self.mask=0x3000
        self.change=change;self.count_reads=0;self.buffer_reads=0;self.mask_reads=0;self.bit_reads=0
        self.bytes={self.scene+0x1d4:struct.pack('<H',7),
                    self.scene+0x1c0:struct.pack('<Q',self.buffer),
                    self.scene+0x1c8:struct.pack('<Q',self.mask),
                    self.mask:b'\x7f\x00\x00\x00',
                    self.buffer:struct.pack('<8f',0,0,0,1,0,0,0,1)}
    def read(self,address,size):
        if address==self.scene+0x1d4:
            self.count_reads+=1
            return struct.pack('<H',6 if self.change=='count' and self.count_reads==2 else 7)
        if address==self.scene+0x1c0:
            self.buffer_reads+=1
            ptr=0x2100 if self.change=='buffer' and self.buffer_reads==2 else self.buffer
            return struct.pack('<Q',ptr)
        if address==self.scene+0x1c8:
            self.mask_reads+=1
            ptr=0x3100 if self.change=='mask_pointer' and self.mask_reads==2 else self.mask
            return struct.pack('<Q',ptr)
        if address in (self.mask,0x3100) and size==4:
            self.bit_reads+=1
            return b'\x3f\x00\x00\x00' if self.change=='mask_bytes' and self.bit_reads==2 else b'\x7f\x00\x00\x00'
        return self.bytes[address][:size]

class CacheOperandTests(unittest.TestCase):
    def run_cache(self,mem):
        module=mod.frozen.base.v4.v2
        old_read,old_pointer=module.read_exact,module.pointer
        module.read_exact=lambda reader,address,size,label:reader.read(address,size)
        module.pointer=lambda reader,address,label:struct.unpack('<Q',reader.read(address,8))[0]
        try:return mod.cache_pass_with_operands(mem,mem.scene,7,[0])
        finally:module.read_exact, module.pointer=old_read,old_pointer

    def test_stable_pass_records_both_complete_operand_sets(self):
        row=self.run_cache(Memory())
        self.assertTrue(all(row['checks'].values()))
        self.assertEqual(row['initial']['count'],7)
        self.assertEqual(row['fresh']['count'],7)
        self.assertEqual(row['initial']['buffer_pointer'],row['fresh']['buffer_pointer'])

    def test_real_comparison_failure_retains_initial_and_fresh_pointer_count_mask(self):
        for changed,key in [('buffer','buffer_pointer_equal'),('mask_pointer','valid_mask_pointer_equal'),
                            ('mask_bytes','valid_mask_bytes_equal'),('count','count_equal')]:
            with self.subTest(changed=changed):
                mem=Memory(changed)
                with self.assertRaisesRegex(ValueError,'Cache pointer/count/mask changed') as caught:
                    self.run_cache(mem)
                evidence=caught.exception.evaluated_cache_evidence
                self.assertFalse(evidence['checks'][key])
                self.assertIn('count_raw_hex',evidence['initial'])
                self.assertIn('buffer_pointer_hex',evidence['initial'])
                self.assertIn('valid_mask_pointer_hex',evidence['initial'])
                self.assertIn('count_raw_hex',evidence['fresh'])
                self.assertIn('buffer_pointer_hex',evidence['fresh'])
                self.assertIn('valid_mask_pointer_hex',evidence['fresh'])
                self.assertIn('valid_mask_raw_hex',evidence['fresh'])
                self.assertFalse(evidence['acceptance'])

    def test_actual_main_saves_failure_sidecar_with_original_and_fresh_operands(self):
        output_dir=Path(tempfile.mkdtemp(prefix='cache-operands-main-',dir=mod.frozen.ROOT/'.scratch')).resolve()
        output=output_dir/'source-cache.json'
        original_capture=mod.frozen.capture
        original_argv=sys.argv
        try:
            def fail_capture(args):
                error=ValueError('Cache pointer/count/mask changed')
                error.evaluated_cache_evidence={
                    'initial':{'buffer_pointer_hex':'0x1000','count_raw_hex':'0700','valid_mask_raw_hex':'7f000000'},
                    'fresh':{'buffer_pointer_hex':'0x2000','count_raw_hex':'0700','valid_mask_raw_hex':'7f000000'},
                    'checks':{'buffer_pointer_equal':False},'acceptance':False}
                raise error
            mod.frozen.capture=fail_capture
            sys.argv=[str(SOURCE),'--pid','123','--expected-process-start-utc-ticks','456',
                      '--owner-token','synthetic-owned-token','--contract','C:/contract.json',
                      '--contract-sha256','0'*64,'--output',str(output)]
            with self.assertRaisesRegex(ValueError,'Cache pointer/count/mask changed'):
                mod.main()
            sidecar=output.with_name(output.name+'.failure.json')
            evidence=json.loads(sidecar.read_text(encoding='utf-8'))
            self.assertEqual(evidence['original_output'],str(output))
            self.assertEqual(evidence['evaluated_cache_evidence']['initial']['buffer_pointer_hex'],'0x1000')
            self.assertEqual(evidence['evaluated_cache_evidence']['fresh']['buffer_pointer_hex'],'0x2000')
            self.assertEqual(evidence['diagnostic_wrapper_sha256'],mod.frozen.sha(SOURCE))
            self.assertEqual(evidence['frozen_reader_sha256'],mod.FROZEN_SHA)
            self.assertFalse(output.exists())
        finally:
            mod.frozen.capture=original_capture;sys.argv=original_argv
            self.assertTrue(output_dir.is_relative_to((mod.frozen.ROOT/'.scratch').resolve()))
            shutil.rmtree(output_dir)

if __name__=='__main__':unittest.main()

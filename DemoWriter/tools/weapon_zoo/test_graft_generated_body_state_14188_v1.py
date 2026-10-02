"""Actual compiled borrower checks against the pinned WB326 donor/recipient corpus."""
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
E=ROOT/'.scratch/pawn326-body-state-transfer-cpu-v1'
BIN=ROOT/'.scratch/current-slotpool-target/debug/graft-generated-body-state.exe'
TARGET=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
DONOR=ROOT/'.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'

class BorrowedBodyTests(unittest.TestCase):
    def test_actual_compiled_612_bits_equal_independent_baseline_and_packet_proposal(self):
        actual=json.loads((E/'compiled-preparation.json').read_text())
        expected=json.loads((E/'transfer-proposal.json').read_text())
        writes={(f['tick'],tuple(f['field_path'])):f['wire_bits'] for f in actual['borrowed_writes']}
        values={(f['target_tick'],tuple(v['target_field_path'])):str(v['bit_length'])+':'+v['bits_hex'] for f in expected['frames'] for v in f['values'].values()}
        self.assertEqual(len(writes),612);self.assertEqual(writes,values)
        self.assertFalse(actual['recipient_restore_available']);self.assertFalse(actual['DEM_written'])
        self.assertEqual([t for t in range(1550,1702) if writes[(t,(12,7))]!=writes[(t-1,(12,7))]],list(range(1675,1702)))
        self.assertEqual({writes[(t,(12,48))] for t in range(1549,1702)},{'1:01'})
        self.assertEqual({writes[(t,(12,49))] for t in range(1549,1702)},{'1:01'})
        self.assertEqual({writes[(t,(12,50))] for t in range(1549,1702)},{'15:023d'})

    def refusal(self, change, needle):
        plan=json.loads((E/'mapping.json').read_text());change(plan['mappings'][0])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'mapping.json';p.write_text(json.dumps(plan));out=Path(d)/'never-created.json'
            result=subprocess.run([str(BIN),'prepare',str(TARGET),str(DONOR),str(p),str(out)],capture_output=True,text=True,timeout=180)
            self.assertNotEqual(result.returncode,0);self.assertIn(needle,result.stderr)
            self.assertFalse(out.exists())

    def test_actual_wrong_donor_serial_refused(self):
        self.refusal(lambda m:m.update(donor_serial=88),'donor body lifetime differs')

    def test_actual_wrong_decoder_field_refused(self):
        self.refusal(lambda m:m['target_paths'].__setitem__(0,[12,54]),'flattened descriptors differ')

    def test_actual_duplicate_tick_refused(self):
        self.refusal(lambda m:m['ticks'].__setitem__(1,copy.deepcopy(m['ticks'][0])),'strictly ordered')

    def test_actual_nonmonotonic_donor_tick_refused(self):
        self.refusal(lambda m:m['ticks'][1].update(donor_tick=6987),'strictly ordered')

if __name__=='__main__':unittest.main()

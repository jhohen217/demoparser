"""Actual full production flow, V6 external-effects fixture only, no native."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
fixture=HERE/'test_noimage_fullflow_resume_14188_v7.py'
source=fixture.read_text().replace('run_corrected_combined_noimage_14188_v7.py','run_corrected_combined_noimage_14188_v8.py').replace('flow_v7','flow_v8').replace('actual_v7_fullflow_fixture','actual_v8_fullflow_fixture').replace('corrected-combined-noimage-run.14188.v7','corrected-combined-noimage-run.14188.v8')
# The fixture Net's paused cursor now reflects an actual settled tick6, separately
# from the helper's unchanged paused-after-load claim0.
source=source.replace("def __init__(self,demo):super().__init__();self.demo=demo", "def __init__(self,demo):super().__init__();self.demo=demo;self.startup_reads=[]")
source=source.replace("    def command(self,c,timeout):", "    def stable_tick(self,*args):\n        if not self.resumed:self.startup_reads.append(args);return 6\n        return super().stable_tick(*args)\n    def command(self,c,timeout):",1)
source=source.replace('Marked tick 0 in','Marked tick 6 in')
source=source.replace("self.assertEqual(r['first_load_resume']['playdemo_dispatches'],0)", "self.assertEqual(r['first_load_resume']['playdemo_dispatches'],0);self.assertEqual(r['first_load_resume']['actual_initial_tick'],6);self.assertEqual(r['first_load_resume']['helper_claimed_paused_tick'],0)")
f=types.ModuleType('actual_v8_fullflow');f.__file__=str(fixture);exec(compile(source,str(fixture),'exec'),f.__dict__)
if __name__=='__main__':unittest.main(module=f,verbosity=2)

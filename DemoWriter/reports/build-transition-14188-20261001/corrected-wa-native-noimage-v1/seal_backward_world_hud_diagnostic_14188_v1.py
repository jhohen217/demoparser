"""CPU-only source/test seal; never prepares, queries or executes a native run."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def pin(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    runner=HERE/'run_backward_world_hud_diagnostic_14188_v1.py';builder=HERE/'build_backward_world_hud_diagnostic_14188_v1.py';test=HERE/'test_backward_world_hud_diagnostic_14188_v1.py'
    assert pin(runner)['sha256']=='A01C1686BB887DF34B78C7BC98F6EFEECAE794B9EAEE6B587625A19A17F258C6'
    out=HERE/'backward-world-hud-diagnostic-v1-cpu-review';out.mkdir(exist_ok=False)
    result=subprocess.run([sys.executable,str(test)],capture_output=True,text=True)
    a=out/'tests.stdout.txt';b=out/'tests.stderr.txt';a.write_text(result.stdout);b.write_text(result.stderr)
    assert result.returncode==0 and 'Ran 9 tests' in result.stderr
    report={'schema':'backward-world-hud-diagnostic-cpu-review.14188.v1','inputs':[pin(Path(__file__)),pin(runner),pin(builder),pin(test),pin(HERE/'run_corrected_combined_noimage_14188_v14.py'),pin(HERE/'read_owned_world_14188_v2.py')],
      'test_execution':{'argv':[sys.executable,str(test)],'returncode':result.returncode,'count':9,'stdout':pin(a),'stderr':pin(b)},
      'test_scope':['Actual schedule function performs 16 seeks for eight independent exact target snapshots, always high7750 before each backward seek.','Wrong high/measurement acknowledgements rejected.','Actual null-owner CS2HUD rows retained globally, selected-owner/global caps and duplicate owned handles rejected.','Generated execution normal-close/full-host-fence tail exactly equals frozen Noimage14; socket init remains inside try/finally.','Actual startup pause function does not dispatch resume or playdemo.'],
      'schedule':[{'anchor':7750,'tick':t,'target':i} for t in [1549,1557,145,146] for i in [298,381]],
      'scope':'All10 world/HUD raw source and CPU body observations, exact selected298/381. Collection cap16 per selected-owner group and64 globalCS2HUD. Presentation failures retained diagnostically.',
      'limits':['Legacy C_CSGOViewModel RTTI is not explicitly enumerated by frozen world reader.','Stable-census comparison failures remain labeled unqualified raw observations; no presentation acceptance.', 'Live physical matrices, GPU visibility, full continuous playback, EOF and ordinary seams are unmeasured.','Clock sampler is optional and not integrated in this source.','Native execution depends on fresh prepared pins, host clearance and root-owned launch.'],
      'native_execution':False,'host_queries':False,'images':0,'acceptance':False,'CPU_pass':True}
    p=out/'review.json';p.write_text(json.dumps(report,indent=2)+'\n');print(p,pin(p)['sha256'])
if __name__=='__main__':main()

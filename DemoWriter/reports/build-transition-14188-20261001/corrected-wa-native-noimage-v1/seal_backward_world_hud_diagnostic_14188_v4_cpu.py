"""Create-only startup CPU review; no native commands or prepare."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;OUT=HERE/'backward-world-hud-diagnostic-v4-cpu-review'
def pin(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    OUT.mkdir();test=HERE/'test_backward_world_hud_diagnostic_14188_v4.py'
    r=subprocess.run([sys.executable,str(test)],capture_output=True,text=True)
    for name,data in [('stdout.txt',r.stdout),('stderr.txt',r.stderr)]:
        with (OUT/name).open('x',encoding='utf-8') as f:f.write(data)
    assert r.returncode==0
    paths=[HERE/'run_backward_world_hud_diagnostic_14188_v4.py',HERE/'run_backward_world_hud_diagnostic_14188_v3.py',HERE/'build_backward_world_hud_diagnostic_14188_v4.py',test,Path(__file__),OUT/'stdout.txt',OUT/'stderr.txt']
    review={'schema':'backward-world-hud-diagnostic-v4-cpu-review.v1','CPU_tests_passed':True,'test_count':8,'native_execution_performed':False,'acceptance':False,'inputs':[pin(p) for p in paths],
        'delta':'Only startup: once timescale1+pause; stable3/20 within0..600; fresh filename/tick ack. No step/replay/resume or redundant exact read bracket at startup.',
        'protected':'Execute function AST equal except run schema; all other function ASTs except prepare/startup unchanged from V3. First7750 and every target exact brackets/ownership/chase and closure unchanged.',
        'cases':['actual observed6 and0','>600 refused','moving stable group refused','fresh ack moved refused','duplicate ack refused','wrong file refused','owner failure dispatches none','builder exact/protected AST+closure'],
        'scope':'Startup measurement diagnostic only; CPU presentation refusals retained. No GPU or ordinary one-tick continuity claim.'}
    with (OUT/'review.json').open('x',encoding='utf-8') as f:json.dump(review,f,indent=2);f.write('\n')
    print(json.dumps(pin(OUT/'review.json')))
if __name__=='__main__':main()

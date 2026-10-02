"""Create-new CPU evidence only; never prepare or control a native session."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
OUT=HERE/'backward-world-hud-diagnostic-v3-cpu-review'
def pin(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    OUT.mkdir()
    test=HERE/'test_backward_world_hud_diagnostic_14188_v3.py'
    run=subprocess.run([sys.executable,str(test)],capture_output=True,text=True)
    for name,value in [('stdout.txt',run.stdout),('stderr.txt',run.stderr)]:
        with (OUT/name).open('x',encoding='utf-8') as f:f.write(value)
    assert run.returncode==0
    paths=[HERE/'run_backward_world_hud_diagnostic_14188_v3.py',HERE/'build_backward_world_hud_diagnostic_14188_v3.py',test,Path(__file__),
        HERE/'run_backward_world_hud_diagnostic_14188_v2_EXECUTED_96BED.py',HERE/'backward-v2-executed-source-provenance.json',
        ROOT/'.scratch/final-14188-backward-hud-world-v2-root/backward-1549-target-298.json',
        ROOT/'.scratch/final-14188-backward-hud-world-v2-root/validation-receipt.json',
        OUT/'stdout.txt',OUT/'stderr.txt']
    report={'schema':'backward-world-hud-diagnostic-v3-cpu-review.v1','CPU_tests_passed':True,'test_count':7,'native_execution_performed':False,'native_admission':False,'acceptance':False,
        'inputs':[pin(p) for p in paths],
        'change':'Unqualified whole-census comparison skips presentation qualification; typed auditor ValueError is retained as failed/unqualified diagnostic result only. Other exception types propagate.',
        'protected':'Exact ownership, cursor and chase observer guard remain fatal. Protected functions and entire finally/closure suffix match executed V2 AST/source.',
        'actual_raw_regression':'Actual1549/298 comparison=false with world_weapon783 eflags volatility is retained by extracted production snapshot function without qualification. Wrong observer and wrong cursor still throw.',
        'scope':'Diagnostic observations only; component and HUD enabled flags are not GPU visibility or physical attachment proof.'}
    with (OUT/'review.json').open('x',encoding='utf-8') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps(pin(OUT/'review.json')))
if __name__=='__main__':main()

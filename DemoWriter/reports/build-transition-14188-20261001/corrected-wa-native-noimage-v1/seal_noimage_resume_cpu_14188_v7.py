"""Create-new CPU receipt for frozen V7; no prepare or native actions."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def main():
    out=HERE/'noimage-first-resume-v7-cpu-review';out.mkdir()
    names=['run_corrected_combined_noimage_14188_v7.py','build_noimage_resume_14188_v7.py','test_noimage_first_resume_14188_v7.py','test_noimage_fullflow_resume_14188_v7.py','run_corrected_combined_noimage_14188_v6.py','test_noimage_flow_14188_v6.py','test_noimage_flow_14188_v4.py','test_native_presentation_14188_v1.py',Path(__file__).name]
    pins={str(HERE/n):sha(HERE/n) for n in names};assert pins[str(HERE/names[0])]=='7E911EA847C547BF612BD442D6F9C079F28AAAF5E9975942D595C981A77BE400';runs=[]
    for n,count in [('test_noimage_first_resume_14188_v7.py',9),('test_noimage_fullflow_resume_14188_v7.py',1)]:
        args=[sys.executable,str(HERE/n)];r=subprocess.run(args,capture_output=True,text=True);p=out/(n+'.json');p.write_text(json.dumps({'argv':args,'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr},indent=2)+'\n');assert r.returncode==0 and f'Ran {count} test' in r.stderr;runs.append({'path':str(p),'sha256':sha(p),'cases':count})
    assert all(sha(p)==h for p,h in pins.items())
    receipt={'schema':'noimage-first-load-resume-cpu-review.14188.v7','pass':True,'sources':pins,'tests':runs,'actual_production_cases':10,'first_stage_playdemo_dispatches':0,'same_process_post_eof_restart_preserved':True,'unchanged_endpoint_checkpoint_24sample_and_closure_suffix_verified':True,'preserved_v6_sha256':pins[str(HERE/'run_corrected_combined_noimage_14188_v6.py')],'native_or_plan_executed':False,'causal_double_play_crash_claim':False,'gpu_visibility':'unproven','acceptance':False}
    dest=out/'review.json';dest.write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({'path':str(dest),'sha256':sha(dest),'tests':10}))
if __name__=='__main__':main()

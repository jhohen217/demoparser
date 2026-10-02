"""Create-new draft CPU receipt. No Plan/native calls."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def main():
    out=HERE/'attachment-v1-cpu-draft-review';out.mkdir();names=['run_named_weapon_attachment_14188_v1.py','audit_named_weapon_attachment_14188_v1.py','read_owned_world_14188_v3.py','read_owned_world_14188_v2.py','attachment-model-orders-14188-v1.json','attachment-model-orders-14188-v2.json','prepare_attachment_sources_14188_v1.py','extend_attachment_models_14188_v1.py','finalize_attachment_runner_14188_v1.py','test_named_weapon_attachment_14188_v1.py','ATTACHMENT_V1_REVIEW.md',Path(__file__).name];pins={str(HERE/n):sha(HERE/n) for n in names}
    r=subprocess.run([sys.executable,str(HERE/'test_named_weapon_attachment_14188_v1.py')],capture_output=True,text=True);log=out/'actual-cpu-tests.json';log.write_text(json.dumps({'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr},indent=2)+'\n');assert r.returncode==0 and 'Ran 15 tests' in r.stderr;assert all(sha(p)==h for p,h in pins.items())
    report={'schema':'named-attachment-draft-cpu-review.14188.v1','cpu_pass':True,'draft_paused':True,'sources':pins,'tests':{'path':str(log),'sha256':sha(log),'cases':15},'native_or_plan_executed':False,'current_VPK_DATA_models':11,'new_DLL_or_ABI':False,'images':0,'genuine_clock_roster_mapping_qualified':False,'current_control_thresholds_qualified':False,'physical_attachment_acceptance':False,'GPU_visibility':'unproven','scope':'Runnable fresh-owned draft; exact current named matrices and same-owner raw pose/structural observations. Genuine mapping/current native control and final binding prerequisites remain.'};dest=out/'review.json';dest.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'path':str(dest),'sha256':sha(dest),'runner_sha256':pins[str(HERE/names[0])]}))
if __name__=='__main__':main()

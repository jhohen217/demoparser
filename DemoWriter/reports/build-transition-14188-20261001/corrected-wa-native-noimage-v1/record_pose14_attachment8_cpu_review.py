"""Create-new CPU review only; never admits the failed native parent."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def main():
    out=HERE/'pose14-attachment8-cpu-draft-review';out.mkdir(exist_ok=False)
    names=['test_pose_attachment_admission_14188_v14.py','test_pose_attachment_flow_14188_v14.py']
    runs=[]
    for n,count in zip(names,[19,11]):
        p=HERE/n;r=subprocess.run([sys.executable,str(p)],capture_output=True,text=True)
        log=out/(p.stem+'.log');log.write_text(r.stdout+r.stderr)
        runs.append({'argv':[sys.executable,str(p)],'returncode':r.returncode,'tests':count,'log':{'path':str(log),'sha256':sha(log)}})
        if r.returncode:raise RuntimeError(n+' failed; actual log retained')
    files=['run_corrected_combined_exact_pose_14188_v14.py','run_named_weapon_attachment_14188_v8.py','build_pose_attachment_admission_14188_v14.py',*names,'run_corrected_combined_noimage_14188_v14.py','run_corrected_combined_exact_pose_14188_v12.py','run_named_weapon_attachment_14188_v7.py','admit_current_control_capture_14188_v2.py','audit_named_weapon_attachment_14188_v3.py','attachment-model-orders-14188-v4.json']
    report={'schema':'pose14-attachment8-cpu-draft-review.v1','cpu_tests_pass':True,'tests':30,'inputs':{str(HERE/n):sha(HERE/n) for n in files},'runs':runs,'native_executed_by_reviewer':False,'native_admission':False,'acceptance_passed':False,'parent_status':'Noimage14 rejected exact ordinary step 144->145 because actual cursor was146; these sources require successful closed Noimage14 and cannot admit that failed run.','scope':['Explicit frozen Noimage14 parent and worker V3 evidence','Both connect and worker installer enclosed by original socket finally','30 exact-target pose and three context stages unchanged','All owned active and inactive attachment captures unchanged','Original measurement, identity, cursor, callback, closure and host fence checks unchanged','Actual B C4, F1 Push and WA Ursus closed control evidence retained by helper2'],'limits':['CPU fixtures stub external processes/worker/socket handoff only; they do not validate a native capture','Current metric calibrates active geometry and flags inactive roots entering that same calibrated relation; named holster calibration is not established','Body render-object resource classification and final GPU drawing remain unproven','One-actor Deagle source qualification/admission remains separate pending actual control and contract review']}
    p=out/'review.json';p.write_text(json.dumps(report,indent=2)+'\n');print(str(p),sha(p))
if __name__=='__main__':main()

"""Create-new CPU review. No native plan, launch, process query or frame work."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def pin(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    out=HERE/'pose11-attachment6-cpu-review';out.mkdir();tests=[]
    for name,count in [('test_pose_attachment_admission_14188_v11.py',14),('test_pose_attachment_flow_14188_v11.py',10)]:
        argv=[sys.executable,str(HERE/name)];r=subprocess.run(argv,capture_output=True,text=True);log=out/(name+'.log');log.write_text(r.stdout+r.stderr);assert r.returncode==0;tests.append({'argv':argv,'returncode':r.returncode,'tests':count,'log':pin(log)})
    files=[HERE/n for n in ['run_corrected_combined_noimage_14188_v11.py','run_corrected_combined_exact_pose_14188_v11.py','run_named_weapon_attachment_14188_v6.py','build_pose_attachment_admission_14188_v11.py','test_pose_attachment_admission_14188_v11.py','test_pose_attachment_flow_14188_v11.py','run_corrected_combined_exact_pose_14188_v10.py','run_named_weapon_attachment_14188_v5.py','run_named_weapon_attachment_14188_v4.py','audit_named_weapon_attachment_14188_v3.py','admit_current_control_capture_14188_v1.py','attachment-model-orders-14188-v4.json']]
    exported=Path('C:/demoparser/DemoWriter/.scratch/final-14188-recipe-export-v4-root/context-recipe-inputs.json')
    receipt={'schema':'pose11-attachment6-cpu-review.v1','pass':True,'tests':tests,'inputs':[pin(p) for p in files],'unchanged_actual_recipe_export':pin(exported),'native_launches':0,'images':0,'acceptance':False,
       'changes':['Explicit successful closed Noimage11 source/schema and all24raw/EOF/checkpoint/normal-exit/full-fence prerequisites.','Transport uses a fresh connection per command; fresh response parsing excludes separately retained pre-dispatch unsolicited bytes. Existing startup once-only step/resume/cursor conditions remain.','Same current-writer whole candidate source-wire14/original absence/resident active-slot provenance is reused without relabel/export.','Pose capture and context execute body unchanged except receipt schema; Attachment6 capture/calibration/closure unchanged except receipt schema.'],
       'limits':['No actual successful Noimage11 receipt exists at CPU seal time; no actual poses or physical attachment control captured.','The C4-only existing control does not qualify Deagle or both paid knives. Missing exact geometry controls remain unmeasured.','Physical pose comparison is separate from render-object resource classification, visible mesh and GPU pixels.']}
    with (out/'review.json').open('x') as f:json.dump(receipt,f,indent=2);f.write('\n')
    print(json.dumps(pin(out/'review.json'),indent=2))
if __name__=='__main__':main()

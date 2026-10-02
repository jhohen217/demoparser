"""CPU-only create-new regression receipt for the unchanged Attachment9."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
OUT=HERE.parent/'attachment9-repeated-seek-cpu-review-v1'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def main():
    OUT.mkdir();test=HERE/'test_attachment9_repeated_seek_schedule_v1.py';r=subprocess.run([sys.executable,str(test)],capture_output=True,text=True)
    (OUT/'tests.stdout.txt').write_text(r.stdout);(OUT/'tests.stderr.txt').write_text(r.stderr)
    if r.returncode:raise ValueError('Actual production regression failed')
    files=[test,Path(__file__),HERE/'run_named_weapon_attachment_14188_v9.py',HERE/'select_reciprocal_named_chase_14188_v1.py',HERE/'test_two_tick_attachment_flow_14188_v9.py',HERE/'test_named_weapon_attachment_14188_v1.py',HERE.parent/'two-tick-geometry-cpu-checkpoint-v1/candidate326-awp-pending-schedule.json',HERE.parent/'two-tick-geometry-cpu-checkpoint-v1/review.json']
    pins={str(p):sha(p) for p in files}
    if pins[str(HERE/'run_named_weapon_attachment_14188_v9.py')]!='7A0CCDCC0D039EE36B85674E7E6F090D719C4C1E891F792D8920A68235CB9AC7':raise ValueError('Frozen Attachment9 changed')
    if pins[str(HERE/'select_reciprocal_named_chase_14188_v1.py')]!='3607867CD8C3FB24CD10C1514D73F31857ECF4F8C7122195900A3031CF4D5600':raise ValueError('Frozen selector changed')
    report={'schema':'attachment9-repeated-seek-cpu-review.14188.v1','pass':True,'tests':3,'returncode':r.returncode,'files':pins,'actual_production_execute_used':True,'external_process_socket_memory_effects_mocked':True,'schedule_labels':['Awp326Direct1549','Awp326Step1549','Awp326Step1551'],'expected_distinct_attempts':3,'expected_preserved_attempt_evidence_files':9,'expected_measurement_rows':6,'expected_step_dispatches':3,'same_seek1547_target326_repeated':True,'qualified_name_and_typed_full_handle_guards_preserved':True,'wrong_second_generation_failure_and_normal_cleanup_tested':True,'runtime_source_modified':False,'native_execution':False,'native_admission':False,'acceptance':False,'correction':'Collision claim withdrawn after inspection of frozen attempt_label branch; unchanged Attachment9 is the reviewed runner.','unused_draft':{'path':str(HERE/'run_named_weapon_attachment_14188_v10.py'),'sha256':sha(HERE/'run_named_weapon_attachment_14188_v10.py'),'prepared':False,'executed':False,'admitted':False,'reason':'Written just before parent withdrew unnecessary successor request; preserved and excluded.'}}
    p=OUT/'review.json'
    with p.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps({'path':str(p),'sha256':sha(p),'tests':3,'native_execution':False}))
if __name__=='__main__':main()

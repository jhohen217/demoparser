"""Create-new CPU seal only; no launch plan or native actions."""
import hashlib,json,subprocess,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
def pin(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    out=HERE/'attachment-calibration-v4-cpu-review';out.mkdir()
    files=[HERE/n for n in ['run_named_weapon_attachment_14188_v4.py','audit_named_weapon_attachment_14188_v3.py','admit_current_control_capture_14188_v1.py','attachment-model-orders-14188-v4.json','build_named_attachment_calibration_14188_v4.py','prepare_c4_existing_control_schedule_14188_v1.py','test_named_attachment_calibration_14188_v4.py','test_named_attachment_flow_14188_v4.py','run_named_weapon_attachment_14188_v3.py','audit_named_weapon_attachment_14188_v2.py']]
    files += [HERE/'c4-current-control-v1'/n for n in ['closed-current-b-c4-proof.json','schedule.json']]
    tests=[]
    for name,count in [('test_named_attachment_calibration_14188_v4.py',12),('test_named_attachment_flow_14188_v4.py',5)]:
        argv=[sys.executable,str(HERE/name)];start=time.monotonic();r=subprocess.run(argv,capture_output=True,text=True);log=out/(name+'.log');log.write_text(r.stdout+r.stderr);assert r.returncode==0
        tests.append({'argv':argv,'returncode':r.returncode,'tests':count,'elapsed_seconds':time.monotonic()-start,'log':pin(log)})
    result={'schema':'attachment-calibration-v4-cpu-review.v1','pass':True,'tests':tests,'inputs':[pin(p) for p in files],'native_launches':0,'images':0,'acceptance':False,
        'changes':['Exact current C4/Deagle shipped rig DATA and current item schema; named root and full bone order digest.','Explicit original closed current B SourceTV control admission, same-capture reciprocal recorded actor, C4 generation and native item49.','Three consecutive ordinary demo ticks, two held matrix brackets each. Fresh exact live handle/owner/model/observer/cursor checks remain mandatory.','Measured inverse(animated wpn) * weapon-root local relation; thresholds equal observed dispersion plus observed held bracket, no world-axis envelope or historical epsilon.','Geometry signature uses exact body+weapon model/rig/RTTI/subclass. Native item42/59 versus repaired516/519 stays separate.'],
        'limits':['No actual attachment capture or calibration has run yet.','B C4 control alone cannot qualify Deagle or paid-knife geometry, nor all inactive owned weapons. Missing exact controls remain unmeasured.','An inactive root inside its own model/subclass active reference is flagged; roots outside are not assigned to an arbitrary nearest holster.','Render object resource classification, mesh draw consumer and GPU visibility remain unproved.','Noimage9/pose9 candidate admission is frozen ancestry here; future Noimage10 requires an additive successor, never relabel this receipt.'],
        'current_c4_demo':{'path':str(HERE.parents[2]/'.scratch/ag2-v29-14188-preaction-run-root-v1-wB/run-db0ad14a48/ag2replay_db0ad14a48.dem'),'sha256':'514770D9531AF306F4B14CDC66410465B0846FDD294CEA3EEC03215CE295760B'},
        'schedule':pin(HERE/'c4-current-control-v1/schedule.json'),'proof':pin(HERE/'c4-current-control-v1/closed-current-b-c4-proof.json')}
    with (out/'review.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(pin(out/'review.json'),indent=2))
if __name__=='__main__':main()

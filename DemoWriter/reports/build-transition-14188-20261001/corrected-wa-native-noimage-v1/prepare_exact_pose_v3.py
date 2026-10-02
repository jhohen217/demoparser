"""Create explicit V5-binding pose adapter without modifying the reviewed V2."""
import hashlib
from pathlib import Path
D=Path(__file__).resolve().parent
old=D/'run_corrected_combined_exact_pose_14188_v2.py';new=D/'run_corrected_combined_exact_pose_14188_v3.py'
assert hashlib.sha256(old.read_bytes()).hexdigest().upper()=='8016232406545496F6A562D468F261CA6D3D2E7ACE1414B52FB10B9B3390466E'
assert not new.exists()
s=old.read_text()
def change(a,b):
    global s
    assert s.count(a)==1,a[:100]
    s=s.replace(a,b)
change("simple=load(HERE/'run_corrected_combined_noimage_14188_v4.py','binding_v4_api')","simple=load(HERE/'run_corrected_combined_noimage_14188_v5.py','binding_v5_api')")
change("require(r.get('schema')=='corrected-combined-noimage-run.14188.v4','Binding receipt is not the reviewed V4 contract')","require(r.get('schema')=='corrected-combined-noimage-run.14188.v5','Binding receipt is not the explicit V5 contract')\n    require('failure' not in r and 'cleanup_failure' not in r and 'post_host_failure' not in r,'Binding contains retained execution or closure failure')\n    require(r.get('pins',{}).get(str(Path(simple.__file__)))==sha(Path(simple.__file__)),'Binding V5 source pin differs')\n    for file,pinned in r['pins'].items():require(sha(file)==pinned,'Binding declared input changed: '+file)")
change("    return r\n\ndef prepare", "    require([x.get('tick') for x in r.get('extra_wf2_snapshots',[])]==simple.WF2_TICKS and all(x.get('checks',{}).get('pass') is True for x in r['extra_wf2_snapshots']),'Binding WF2 six snapshots failed/incomplete')\n    knife=r.get('selected_knife_snapshot',{});require(knife.get('tick')==1549 and knife.get('target')==381 and knife.get('checks',{}).get('pass') is True,'Binding selected Ursus snapshot failed')\n    verdict=simple.presentation_verdict(r);require(verdict==r.get('presentation_verdict') and verdict['pass'] is True,'Binding presentation verdict failed or changed')\n    for row in [*r['snapshots'],*r['extra_wf2_snapshots'],knife]:\n        raw=Path(row['path']);require(sha(raw)==row['sha256'],'Binding snapshot raw input changed')\n        observed=json.loads(raw.read_text());expected=simple.expected_at(row['tick'])\n        checks=simple.numeric_checks(observed,expected);checks['presentation_prerequisites']=simple.load(simple.AUDITOR,'pose_binding_reaudit').audit(observed)\n        require(checks==row['checks'],'Binding raw snapshot no longer reproduces its checks')\n        require(observed['target']['pawn_full_handle']&0x7fff==row['target'] and observed['observer_target_is_census_target'] is True and observed['observer_camera']['local_current_pawn']['observer'].get('mode_u8')==3,'Binding selected target differs')\n    return r\n\ndef prepare")
s=s.replace('corrected-combined-exact-pose-plan.14188.v2','corrected-combined-exact-pose-plan.14188.v3').replace('corrected-combined-exact-pose-run.14188.v2','corrected-combined-exact-pose-run.14188.v3')
with new.open('x',encoding='utf-8') as f:f.write(s)
print(new,hashlib.sha256(new.read_bytes()).hexdigest().upper())

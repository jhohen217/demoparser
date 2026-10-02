"""Create an additive runner; never overwrite its frozen parent."""
from pathlib import Path
import hashlib
HERE=Path(__file__).resolve().parent
old=HERE/'run_named_weapon_attachment_14188_v3.py'
assert hashlib.sha256(old.read_bytes()).hexdigest().upper()=='7CB7038E8C62C56355E2B7B4A3DB6617DC2940C5A252C1A96D0EC56F9A2EC720'
t=old.read_text();t=t.replace('audit_named_weapon_attachment_14188_v2.py','audit_named_weapon_attachment_14188_v3.py').replace('attachment-model-orders-14188-v3.json','attachment-model-orders-14188-v4.json')
t=t.replace("STATIC=HERE/'hlae-named-attachment-static-v1.json'", "STATIC=HERE/'hlae-named-attachment-static-v1.json'\nCONTROL=HERE/'admit_current_control_capture_14188_v1.py'\ncontrol_admission=load(CONTROL,'current_control_admission')")
t=t.replace("named-weapon-attachment-schedule.14188.v1","named-weapon-attachment-schedule.14188.v2")
t=t.replace("'item_definition_index','subclass_id'}","'item_definition_index','subclass_id','geometry_key','weapon_model'}")
t=t.replace("        require(type(r['label'])", "        require(type(r['geometry_key']) is str and r['geometry_key'].isalnum() and 1<=len(r['geometry_key'])<=40,'Unsafe geometry key')\n        require(type(r['weapon_model']) is str and r['weapon_model'].startswith('weapons/models/'),'Explicit current weapon model required')\n        require(type(r['label'])")
start=t.index('        require(sha(proof)==proof_sha.upper()');end=t.index('    else:',start)
t=t[:start]+"        q=control_admission.admit(proof,proof_sha,demo,pin)\n        require(all(r['target_index']==q['recorded_actor']['index'] and r['pawn_model']==q['recorded_actor']['model'] and r['tick'] in q['active_control']['public_ticks'] and r['subclass_id']==q['active_control']['subclass_id'] and r['item_definition_index'] in q['active_control']['allowed_live_item_definitions'] and r['weapon_model']==q['active_control']['weapon_model'] for r in samples),'Control schedule differs from exact recorded actor/geometry')\n"+t[end:]
t=t.replace('named-weapon-attachment-run.14188.v3','named-weapon-attachment-run.14188.v4').replace('named-weapon-attachment-plan.14188.v3','named-weapon-attachment-plan.14188.v4')
t=t.replace('MODEL,STATIC,schedule','MODEL,STATIC,CONTROL,schedule')
t=t.replace("    pins[str(original)]=sha(original)","    pins[str(original)]=sha(original)\n    previous=HERE/'run_named_weapon_attachment_14188_v3.py';require(sha(previous)=='7CB7038E8C62C56355E2B7B4A3DB6617DC2940C5A252C1A96D0EC56F9A2EC720','Frozen attachment V3 changed');pins[str(previous)]=sha(previous)\n    pins[str(Path(metric.old.__file__))]=sha(metric.old.__file__)")
t=t.replace("    owned=[w,*r['target']['inactive_same_owner']]", "    require(w['presentation']['scene_model_name']==sample['weapon_model'],'Exact active weapon model differs')\n    owned=[w,*r['target']['inactive_same_owner']]")
t=t.replace("result.update(label=label,public_tick=sample['tick']", "result.update(label=label,geometry_key=sample['geometry_key'],public_tick=sample['tick']")
start=t.index("                        control=json.loads(Path(plan['genuine_control_receipt']['path']).read_text());refs=");end=t.index("                    write(out/(tag+'-measurements.json')",start)
t=t[:start]+"                        control=json.loads(Path(plan['genuine_control_receipt']['path']).read_text());result['local_binding_comparison']=metric.assess(control['local_binding_calibration'],result)\n"+t[end:]
t=t.replace("            receipt['measurement_complete']=", "            if plan['kind']=='genuine':receipt['local_binding_calibration']=metric.calibrate(receipt['measurements'])\n            receipt['measurement_complete']=")
t=t.replace("'Current control residuals are measurements, no invented tolerance or pixel visibility proof.'", "'Local reference uses actual control dispersion+held bracket only; missing geometry controls are explicitly unmeasured, not accepted.'")
with (HERE/'run_named_weapon_attachment_14188_v4.py').open('x') as f:f.write(t)
print(hashlib.sha256(t.encode()).hexdigest().upper())

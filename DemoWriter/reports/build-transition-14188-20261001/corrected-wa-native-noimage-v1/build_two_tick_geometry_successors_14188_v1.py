"""Create-only additive Pose15/Attachment9. Never executes native commands."""
import ast,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok:raise ValueError(msg)
def replace(s,a,b):
    require(s.count(a)==1,'Expected unique transform missing: '+a[:80]);return s.replace(a,b)
def create(name,s):
    ast.parse(s);p=HERE/name
    with p.open('x',encoding='utf-8',newline='\n') as f:f.write(s)
    print(name,sha(p))
def main():
    p=HERE/'run_corrected_combined_exact_pose_14188_v14.py';require(sha(p)=='91FAC6839C20B936DD874B5A9366E6199803FD22DC07C608CBD00B69E0CC5B4E','Pose14 changed');s=p.read_text()
    s=replace(s,"require=simple.require;sha=simple.sha;write=simple.write","cadence=load(HERE/'two_tick_geometry_contract_14188_v1.py','two_tick_geometry_contract')\nrequire=simple.require;sha=simple.sha;write=simple.write")
    start=s.index('def admit_binding(');end=s.index('\ndef prepare(',start)
    s=s[:start]+'''def admit_binding(path,pin,candidate,candidate_sha):
    return cadence.admit(path,pin,candidate,candidate_sha,load,admit_query_worker)

'''+s[end:]
    s=s.replace('14188.v14','14188.v15')
    s=replace(s,"context_groups=[{'target':298,'seek':144,'endpoint':145},{'target':143,'seek':1314,'endpoint':1315},{'target':298,'seek':1548,'endpoint':1549}]","context_groups=[]")
    s=replace(s,'total_context_steps=3','total_context_steps=0')
    s=replace(s,"groups=[{'seek':1547,'steps':[1548,1549,1550],'target':298}]","groups=[{'seek':1547,'steps':[1549,1551],'capture_ticks':[1547,1549,1551],'target':298}]")
    s=s.replace('ordinary1548_1549_1550_each10target_captures','actual1547_1549_1551_each10target_captures').replace("'three_selected_prestep_forwarded_recipe_traces',",'')
    s=replace(s,"p['pins'].update(recipe_pins)","p['pins'].update(recipe_pins)\n    p['pins'][str(Path(cadence.__file__))]=sha(cadence.__file__)\n    p['diagnostic_admission']=admit_binding(binding,binding_sha,candidate,pin)\n    p['full_noimage_validation_passed']=False\n    p['forwarded_context_steps_omitted']='Old cutoff/active-context join assumes +1; no relabelled intermediate callbacks'\n    p['source_expected'].update({str(t):simple.expected_at(t) for t in (1547,1549,1551)})\n    p['preserved_pose14_sha256']='91FAC6839C20B936DD874B5A9366E6199803FD22DC07C608CBD00B69E0CC5B4E'\n    p['pins'][str(HERE/'run_corrected_combined_exact_pose_14188_v14.py')]=p['preserved_pose14_sha256']")
    s=replace(s,"for tick in [1548,1549,1550]:\n                receipt.setdefault('ordinary_steps',[]).append(simple.ordinary_step(nc,tick,sess.assert_owned))","for tick in [1547,1549,1551]:\n                if tick!=1547:receipt.setdefault('ordinary_steps',[]).append(cadence.step(nc,tick,sess.assert_owned,simple.exact_tick))\n                else:simple.exact_tick(nc,tick)")
    start=s.index("            _,recipe_indexes,_=recipes.admit(");end=s.index("            receipt['limits']=",start)
    s=s[:start]+"            receipt['context_traces']=[]\n            receipt['context_streams_measured']=False\n            receipt['diagnostic_admission']=plan['diagnostic_admission']\n            receipt['full_noimage_validation_passed']=False\n"+s[end:]
    s=s.replace(" and receipt.get('all3_context_streams_closed') is True",'')
    s=replace(s,"base+['launch','--fps-max','60']","base+['launch','--fps-max','256']")
    s=s.replace('Additive V6 source-wire14: original30 exact poses plus3 passive pre-step context traces.','Additive observed two-public-tick geometry: 30 exact poses at1547/1549/1551.')
    s=s.replace('Prepare-only default. Requires successful closed binding validator evidence for\nsame final candidate. Original 842C producer/signatures/ABI remain unchanged.','Prepare-only default. Admits a qualified, normally closed partial diagnostic;\noriginal failure is retained and full fidelity is not claimed. ABI unchanged.')
    s=replace(s,"    p['pins'][str(HERE/'run_corrected_combined_exact_pose_14188_v14.py')]=p['preserved_pose14_sha256']","    p['pins'][str(HERE/'run_corrected_combined_exact_pose_14188_v14.py')]=p['preserved_pose14_sha256']\n    p.update(first_load_resume=False,startup_bounded_step_required=False,checkpoint_seeks=[],extra_wf2_snapshot_ticks=[],extra_he_snapshot_ticks=[],launch_fps_max_requested=256,backward_anchor_tick=7750,public_ticks=[1547,1549,1551],context_steps_measured=False,scope='Diagnostic exact-target post-original geometry, not full Noimage14 acceptance')")
    s=replace(s,"            simple.record_console_commands(nc,out,sess.assert_owned)","            simple.record_console_commands(nc,out,sess.assert_owned)\n            receipt['startup_pause']=cadence.startup(nc,helper,demo,sess,out,load)\n            receipt['backward_anchor']=helper.seek_paused_tick(nc,plan['backward_anchor_tick']);simple.exact_tick(nc,plan['backward_anchor_tick'])")
    create('run_corrected_combined_exact_pose_14188_v15.py',s)
    p=HERE/'run_named_weapon_attachment_14188_v8.py';require(sha(p)=='24846CA6F53E0DAAE6BADB6A56142D09ACB85AC2945E7D9A7A61E4ABDFA521CD','Attachment8 changed');s=p.read_text()
    s=s.replace('run_corrected_combined_exact_pose_14188_v14.py','run_corrected_combined_exact_pose_14188_v15.py').replace('14188.v8','14188.v9').replace('named-weapon-attachment-schedule.14188.v2','named-weapon-attachment-schedule.14188.v3')
    s=replace(s,"READER=HERE/'read_owned_world_14188_v3.py'","READER=HERE/'read_owned_world_14188_v4.py'")
    s=replace(s,"MODEL=HERE/'attachment-model-orders-14188-v4.json'","MODEL=HERE/'attachment-model-orders-14188-awp-v2.json'")
    s=replace(s,"r['steps']==list(range(r['seek']+1,r['tick']+1)) and (r['steps'] or r['seek']==r['tick'])","r['steps']==list(range(r['seek']+2,r['tick']+1,2)) and r['tick']>=r['seek'] and (r['tick']-r['seek'])%2==0")
    s=s.replace('Only exact ordinary1 stepping/direct paused seek','Only exact +2 ordinary cadence/direct paused seek')
    s=replace(s,"metric.models();contract=","metric.models(MODEL);contract=")
    s=replace(s,"    rows=contract.get('samples');require(type(rows) is list and 1<=len(rows)<=8,'Samples bounded1..8')","    rows=contract.get('samples');require(type(rows) is list and 1<=len(rows)<=8,'Samples bounded1..8')\n    require(type(contract.get('backward_anchor_tick')) is int and 0<contract['backward_anchor_tick']<=10000000 and all(contract['backward_anchor_tick']>r['seek'] for r in rows),'Explicit backward anchor beyond sample seeks required')")
    s=replace(s,"manifest=metric.models()","manifest=metric.models(MODEL)")
    s=replace(s,"simple.ordinary_step(nc,tick,sess.assert_owned)","parent.cadence.step(nc,tick,sess.assert_owned,simple.exact_tick)")
    s=replace(s,"base+['launch','--fps-max','60']","base+['launch','--fps-max','256']")
    s=replace(s,"body_render_object_observations=after['render_object_observations'],raw_component_observations=after['raw_components']","body_render_object_observations=after['render_object_observations'],raw_component_observations=after['raw_components'],holster_cache_observations=after['holster_cache_observations']")
    # Filled from actual create-only generated Pose15 bytes, not a stale executable pin.
    s=replace(s,"sha(Path(parent.__file__))=='91FAC6839C20B936DD874B5A9366E6199803FD22DC07C608CBD00B69E0CC5B4E'","sha(Path(parent.__file__))=='"+sha(HERE/'run_corrected_combined_exact_pose_14188_v15.py')+"'")
    s=replace(s,"if kind=='candidate':pins.update(parent.admit_query_worker(proof,json.loads(Path(proof).read_text())))","if kind=='candidate':pins.update(parent.admit_query_worker(proof,json.loads(Path(proof).read_text())))\n    pins[str(Path(parent.cadence.__file__))]=sha(parent.cadence.__file__)\n    pins.update(reader.cache.verify())\n    pins[str(reader.ANCESTRY)]=reader.ANCESTRY_SHA\n    pins[str(Path(reader.old.__file__))]=reader.OLD_SHA")
    s=replace(s,"pins.update(reader.cache.verify())","pins.update(reader.cache.verify())\n    pins[str(Path(reader.observer.__file__))]=sha(reader.observer.__file__)\n    pins[str(Path(reader.observer.old.__file__))]=reader.observer.OLD_SHA")
    s=replace(s,"'observer_control_index':contract['observer_control_index'],'genuine_control_receipt'","'observer_control_index':contract['observer_control_index'],'backward_anchor_tick':contract['backward_anchor_tick'],'genuine_control_receipt'")
    s=replace(s,"            simple.record_console_commands(nc,out,sess.assert_owned)","            simple.record_console_commands(nc,out,sess.assert_owned)\n            receipt['startup_pause']=parent.cadence.startup(nc,helper,demo,sess,out,load)")
    s=replace(s,"label=sample['label'];helper.seek_paused_tick(nc,sample['seek']);","label=sample['label'];receipt.setdefault('backward_anchors',[]).append(helper.seek_paused_tick(nc,plan['backward_anchor_tick']));simple.exact_tick(nc,plan['backward_anchor_tick']);helper.seek_paused_tick(nc,sample['seek']);")
    # Additive reader exports old static dependencies for the existing prepare call shape.
    create('run_named_weapon_attachment_14188_v9.py',s)
if __name__=='__main__':main()

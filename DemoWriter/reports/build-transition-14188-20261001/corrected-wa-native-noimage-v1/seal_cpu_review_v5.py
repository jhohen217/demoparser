"""Create-new CPU review only; never prepare a candidate or control native apps."""
import ast,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
D=Path(__file__).resolve().parent;OUT=D/'cpu-review-v5.json'
assert not OUT.exists()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
sources=['run_corrected_combined_noimage_14188_v5.py','read_owned_world_14188_v2.py','read_body_render_objects_14188_v1.py','audit_native_presentation_14188_v1.py','qualify_presentation_assets_14188_v1.py','run_corrected_combined_exact_pose_14188_v3.py','prepare_exact_pose_v3.py','seal_cpu_review_v5.py']
tests=[('test_native_presentation_14188_v1.py',15),('test_body_render_objects_14188_v1.py',10),('test_read_owned_world_14188_v2.py',13),('test_noimage_control_14188_v5.py',14),('test_noimage_flow_14188_v5.py',5),('test_noimage_async_ack_14188_v5.py',7),('test_exact_pose_admission_14188_v3.py',10)]
parents={'run_corrected_combined_noimage_14188_v4.py':'12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B','run_corrected_combined_exact_pose_14188_v2.py':'8016232406545496F6A562D468F261CA6D3D2E7ACE1414B52FB10B9B3390466E','owned_passive_pose_helper_14188_v2.py':'699B8238C64646487B9E33A8898A90B20FCC57AC2410678479E960D6AA816BF6'}
for name,h in parents.items():assert sha(D/name)==h
pins={str(D/name):sha(D/name) for name in [*sources,*[x[0] for x in tests],*parents]}
for name in sources:ast.parse((D/name).read_text(),filename=str(D/name))
rows=[]
for name,count in tests:
    log=D/(name.removesuffix('.py')+'-sealed.log');assert not log.exists()
    command=[sys.executable,str(D/name)];result=subprocess.run(command,capture_output=True,text=True)
    with log.open('x',encoding='utf-8') as f:f.write(result.stdout+result.stderr)
    assert result.returncode==0 and 'Ran '+str(count)+' tests in' in result.stderr,(name,result.returncode,log)
    rows.append({'script':str(D/name),'command':command,'test_count':count,'returncode':result.returncode,'log':str(log),'log_sha256':sha(log)})
spec=importlib.util.spec_from_file_location('review_catalog',D/'audit_native_presentation_14188_v1.py');audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)
asset_pins=audit.verify_asset_inputs();pins.update(asset_pins);pins[str(audit.ASSETS)]=sha(audit.ASSETS)
for p,h in pins.items():assert sha(p)==h
receipt={'schema':'corrected-combined-noimage-v5-and-pose-v3.CPU-review.v1','pins':pins,'tests':rows,'test_count':sum(r['test_count'] for r in rows),'all_CPU_tests_passed':True,'native_execution_performed':False,'candidate_prepare_or_plan_performed':False,'installed_file_writes':False,'images':0,'frozen_parents_unchanged':parents,'base_snapshot_ticks':[145,146,1315,1316,1317,1549,1548,1549,1550],'extra_wf2_snapshot_ticks':[2178,2179,2180,2278,2279,2280],'selected_knife_extra':{'tick':1549,'source_pawn':381,'item':519,'subclass':1338637359,'ordinary_steps':0},'proof_scope':['Exact selected actor HUD singleton and identity/model/econ; nonselected missing proxy is unmeasured.','Fresh shipped Phoenix/SAS thirdperson group masks, exact516/519 knife models, exact current M4S RTTI/primary-vtable/COL/subclass4152478990/item60/model branch. Source M4S item remains absent.','All10 component owner/type/list structure and per-pass58/A8/dormancy/meshgroup, at least one bit1 candidate in complete bounded list; hidden subobjects allowed. Actual body object identity unestablished.','New V5 production flow preserves direct paused1549 failure even if warm stepping passes and retains all16 samples before final presentation verdict.','PoseV3 admits only explicit closed successful V5, all declared pins and16 raw hashes/recomputed checks; unchanged842C passive producer/ABI and30 captures in one fresh owner.'], 'limits':['No actual native measurements in this review; root must bind final combined candidate after remaining source-window grafts.','No GPU pixels, draw submission, simultaneous ten-actor frame, multiple screen-visible hand-weapon count, or pose continuity threshold proof.','Owned inactive parent links can be holsters; no inferred hand-attachment index or closest-point rule.','Preserved gentle-closure utility can encounter a natural-exit birth-query race; receipt must keep failure and require separate exact-absence recovery.','prepare_noimage_v5.py is an initial draft generator, not a reproduction claim for the final amended V5 source.'], 'runtime_budget_seconds':{'V5':1200,'V5_post_inert_TIME_WAIT_drain':180,'optional_pose_V3':900,'pose_post_inert_TIME_WAIT_drain':180},'acceptance':False}
with OUT.open('x',encoding='utf-8') as f:json.dump(receipt,f,indent=2);f.write('\n')
print(json.dumps({'report':str(OUT),'sha256':sha(OUT),'tests':receipt['test_count'],'native':False,'source_pins':{name:sha(D/name) for name in sources}}))

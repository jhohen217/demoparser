"""Create additive reader and V5; frozen V4 and its receipt lineage stay intact."""
from pathlib import Path
import hashlib
D=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def changes(s,a,b):assert s.count(a)==1,a[:100];return s.replace(a,b)
reader=D/'read_owned_world_14188_v2.py';assert not reader.exists()
s=(D/'read_owned_world_14188_v1.py').read_text()
extra="RENDER_OBJECTS=HERE/'read_body_render_objects_14188_v1.py'\nRENDER_OBJECTS_SHA='"+sha(D/'read_body_render_objects_14188_v1.py')+"'\n"
s=changes(s,"HISTORY=owned.HISTORY_HELPER\n",'HISTORY=owned.HISTORY_HELPER\n'+extra)
s=changes(s,"    body_observations=[]", "    body_observations=[];render_observations=[]\n    require(sha(RENDER_OBJECTS)==RENDER_OBJECTS_SHA,'Supplemental render reader changed')\n    render=load(RENDER_OBJECTS,'wa_current_render_objects')")
s=changes(s,"        body_observations.append({'source_pawn':i['index'],'full_handle':i['handle'],'readiness':rd,'phase0_history':hi})", "        body_observations.append({'source_pawn':i['index'],'full_handle':i['handle'],'readiness':rd,'phase0_history':hi})\n        # Ancillary flags are observations, not stable identity/body admission.\n        try:\n            observation=render.snapshot(reader,i,client,build.CLIENT_SHA256,lambda j:census.identity(reader,system,j,client,size),lambda:owned.clock(reader,client),cap=8)\n            render_observations.append({'source_pawn':i['index'],'qualified':True,'observation':observation})\n        except Exception as ex:\n            render_observations.append({'source_pawn':i['index'],'qualified':False,'identity':i,'error':{'type':type(ex).__name__,'message':str(ex)}})")
s=changes(s,"'raw_components':raw,'actor_summaries':actor_summaries,'body_observations':body_observations,", "'raw_components':raw,'actor_summaries':actor_summaries,'body_observations':body_observations,'render_object_observations':render_observations,")
s=changes(s,"SCHEMA,SCHEMA_PROOF,READINESS,HISTORY]",'SCHEMA,SCHEMA_PROOF,READINESS,HISTORY,RENDER_OBJECTS]')
s=changes(s,"'entity_system_join':join,**result", "'entity_system_join':join,'client_module_base':hex(client),**result")
s=s.replace('owned-world-HUD-census.14188.v1','owned-world-HUD-census.14188.v2');reader.write_text(s)
old=D/'run_corrected_combined_noimage_14188_v4.py';assert sha(old)=='12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B'
new=D/'run_corrected_combined_noimage_14188_v5.py';assert not new.exists();s=old.read_text()
s=changes(s,"READER=HERE/'read_owned_world_14188_v1.py'", "READER=HERE/'read_owned_world_14188_v2.py'")
s=changes(s,"ROSTER=[95,143,152,177,211,213,298,302,326,381]", "ROSTER=[95,143,152,177,211,213,298,302,326,381]\nAUDITOR=HERE/'audit_native_presentation_14188_v1.py'\nAUDITOR_SHA='"+sha(D/'audit_native_presentation_14188_v1.py')+"'\nWF2_TICKS=[2178,2179,2180,2278,2279,2280]")
s=changes(s,"    paths=[Path(__file__),OWNED,READER,world.SCHEMA", "    require(sha(AUDITOR)==AUDITOR_SHA,'Presentation auditor source differs');auditor=load(AUDITOR,'prepared_presentation_auditor');catalog=auditor.assets()\n    paths=[Path(__file__),OWNED,READER,world.RENDER_OBJECTS,AUDITOR,auditor.ASSETS,Path(catalog['items_game']['path']),Path(catalog['vpk']['path']),world.SCHEMA")
s=changes(s,"    paths += [body.SOURCE", "    paths += [Path(x['compiled_DATA']['path']) for x in catalog['body_models'].values()]\n    paths += [Path(x['compiled_DATA']['path']) for x in catalog['knife_variants'].values()]\n    paths += [Path(catalog['m4s_exact_identity_branch']['compiled_DATA']['path'])]\n    paths += [body.SOURCE")
s=changes(s,"{'seek':1547,'steps':[1548,1549,1550],'target':298}]", "{'seek':1547,'steps':[1548,1549,1550],'target':298},\n        {'seek':2177,'steps':[2178,2179,2180],'target':95},\n        {'seek':2277,'steps':[2278,2279,2280],'target':95}]")
s=changes(s,"for t in [145,146,1315,1316,1317,1548,1549,1550]", "for t in [145,146,1315,1316,1317,1548,1549,1550,*WF2_TICKS]")
s=changes(s,"'installed_all7_verified_at_prepare':True", "'installed_all7_verified_at_prepare':True,'preserved_v4_source_sha256':'12A93D149F19B95A1CC7577FED0A356990C6F005B13059C160012917EAB9F04B','extra_wf2_snapshot_ticks':WF2_TICKS")
s=changes(s,"'class_equal':actual==e['weapon_class']", "'class_equal':load(AUDITOR,'active_presentation_class').same_class(active,e,int(readback.get('client_module_base','0x0'),0))['equal']")
s=changes(s,"        receipt['snapshots'].append({'tick':tick", "        store='extra_wf2_snapshots' if tick in WF2_TICKS else 'snapshots'\n        receipt.setdefault(store,[]).append({'tick':tick")
# Exact source is read below to avoid mirrored assumptions about snapshot syntax.
s=changes(s,"        checks=numeric_checks(r,plan['source_expected'][str(tick)])", "        checks=numeric_checks(r,plan['source_expected'][str(tick)])\n        presentation=load(AUDITOR,'active_presentation_audit').audit(r)\n        checks['presentation_prerequisites']=presentation")
s=s.replace('corrected-combined-noimage-native-plan.14188.v4','corrected-combined-noimage-native-plan.14188.v5').replace('corrected-combined-noimage-run.14188.v4','corrected-combined-noimage-run.14188.v5')
new.write_text(s)
print(new,sha(new));print(reader,sha(reader))

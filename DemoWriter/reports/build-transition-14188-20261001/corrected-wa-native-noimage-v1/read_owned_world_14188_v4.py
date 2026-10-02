"""Additive holster observations in the frozen world reader's owned bracket."""
import argparse,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import read_owned_world_14188_v3 as old
import read_weapon_holster_cache_14188_v1 as cache
import read_observer_camera_state_14188_v2 as observer
build=old.build;owned=old.owned;census=old.census
SCHEMA=old.SCHEMA;SCHEMA_PROOF=old.SCHEMA_PROOF;READINESS=old.READINESS;HISTORY=old.HISTORY;RENDER_OBJECTS=old.RENDER_OBJECTS
ANCESTRY=old.ROOT/'tools/weapon_zoo/read_legacy_viewmodel_slots_14188_v1.py'
ANCESTRY_SHA='4FB82F4E7B37A8B43026A01F80970597EDCA239411B3AA3C9F9A0DAA9DACE1F5'
OLD_SHA='A436A039805A63E4A4857CF8153E54C5644A0C7D507F19041C04BBC41084DA91'
def capture(a):
    # The original source is separately pinned below and in every output.
    cache.verify();old.require(old.sha(old.__file__)==OLD_SHA,'Frozen world reader V3 changed');old.require(old.sha(ANCESTRY)==ANCESTRY_SHA,'Qualified ancestry reader changed')
    ancestry=old.load(ANCESTRY,'holster_current_ancestry')
    observer.verify_inputs()
    pins={str(Path(__file__)):old.sha(__file__),str(Path(old.__file__)):old.sha(old.__file__),str(ANCESTRY):ANCESTRY_SHA,str(Path(observer.__file__)):old.sha(observer.__file__),str(Path(observer.old.__file__)):observer.OLD_SHA,**cache.verify()}
    acquire=old.acquire
    def enriched(reader,client,system,size,schema,target_index,expected_handle=None,observer_control_index=298):
        result=acquire(reader,client,system,size,schema,target_index,expected_handle,observer_control_index)
        rows=[result['target']['active'],*result['target']['inactive_same_owner']];old.require(1<=len(rows)<=16,'Owned cache weapon cap')
        identify=lambda i:old.census.identity(reader,system,i,client,size)
        clock=lambda:old.owned.clock(reader,client)
        observations=[]
        for row in rows:
            item=row['identity'];names=ancestry.ancestry(reader,item,client,size)
            passes=[cache.snapshot(reader,item,identify,clock,admitted_client_sha256=old.build.CLIENT_SHA256.upper(),ancestry_names=names) for _ in range(2)]
            observations.append({'handle':item['handle'],'active':item['handle']==result['target']['active']['identity']['handle'],'model':row['presentation']['scene_model_name'],'before':passes[0],'after':passes[1],**cache.compare(*passes)})
        final=clock();old.require(old.cursor(final)==old.cursor(result['raw_clock_bracket'][0]),'Ancillary holster reads moved cursor')
        result['raw_clock_bracket'].append(final);result['holster_cache_observations']=observations
        return result
    old.acquire=enriched
    original_observer=old.owned.observer.read_state;old.owned.observer.read_state=observer.read_state
    try:r=old.capture(a)
    finally:old.acquire=acquire;old.owned.observer.read_state=original_observer
    old.require(all(old.sha(p)==h for p,h in pins.items()),'Holster reader source changed')
    r['schema']='owned-world-HUD-holster-census.14188.v4';r['sources'].update(pins);r['holster_cache_scope']='Selected actor owned weapons; mutable cache observations excluded from original stable comparison'
    return r
def main():
    p=argparse.ArgumentParser();p.add_argument('--pid',type=int,required=True);p.add_argument('--expected-process-start-utc-ticks',type=int,required=True);p.add_argument('--owner-token',required=True);p.add_argument('--target-index',type=int,required=True);p.add_argument('--observer-control-index',type=int,default=298);p.add_argument('--expected-handle',type=lambda s:int(s,0));p.add_argument('--observer-only',action='store_true');p.add_argument('--output',type=Path,required=True);a=p.parse_args();old.require(not a.output.exists(),'Create-new output required');r=capture(a)
    with a.output.open('x',encoding='utf-8') as f:json.dump(r,f,indent=2);f.write('\n')
    print(json.dumps({'path':str(a.output),'sha256':old.sha(a.output),'native_calls_or_writes':False}))
if __name__=='__main__':main()

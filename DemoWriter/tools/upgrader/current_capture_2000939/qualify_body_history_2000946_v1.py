"""Check source-driven state convergence before a same-generation second life."""
import collections,csv,hashlib,itertools,json,subprocess
from .. import build_full_living_body_aim_pilot_v1 as B
from ..build_single_life_body_cohort_v1 import construct


def main():
    S=B.io.SCRATCH;out=S/'pawn213-history-convergence-2000946-v1';out.mkdir(exist_ok=False)
    _,admission=B.io.document(S/'source-body-phase-admission-r22-2000943-v1.json');entry=next(a for a in admission['actors']if a['actor']['pawn']==213)
    _,actions=B.io.document(entry['actions']['path']);_,base=B.io.document(S/'full-living-pawn302-body-aim-2000943-v2.plan.json')
    qr,q=B.io.document(base['overlay_qualification']['path']);_,cat=B.io.document(q['catalog']['path']);_,rules=B.io.document(q['deploy_rules']['path']);clips={}
    for ref in cat['batches']:
        actual,value=B.io.document(ref['path']);B.io.require(actual==ref,'Clip metadata changed');clips.update((r['name'],r['metadata'])for r in value['clips'])
    tools=B.Toolset();contexts=B.AimWeaponContexts.current();mapping=B.ResourceIndexMap.current();raw=out/'temporary-body.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',base['source']['path'],'--entity','213','--from','1','--to','6570','--output',str(raw)],check=True,capture_output=True,timeout=120)
    models=[]
    for hand,action,recovery in itertools.product((False,True),repeat=3):
        model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=entry['actor']['pawn_wire'],interval=base['interval'],settings=q['settings'],initial_context=dict(category=3,type=15),initial_hand_enabled=hand,initial_action_active=action,initial_recovery_active=recovery)
        models.append(dict(model=model,state={},initial=dict(hand=hand,action=action,recovery=recovery)))
    # Each blend is independent once the source context/event stream is fixed.
    # Exercise both stable modes and partial progress in each transition direction;
    # recovery may have either native in/out duration, and prior grip is unknown.
    for channel in ('hand','action','recovery','grip'):
        for mode in (0,1,2,3):
            for fraction in ((0.,)if mode in(0,3)else(0.,.25,.5,.999)):
                for alternate in ((False,True)if channel in('recovery','grip')else(False,)):
                    model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=entry['actor']['pawn_wire'],interval=base['interval'],settings=q['settings'],initial_context=dict(category=3,type=15),initial_hand_enabled=True,initial_action_active=False,initial_recovery_active=False)
                    blend=getattr(model.overlay,channel)
                    if channel=='grip':
                        blend.previous=dict(category=7,type=31)if alternate else dict(category=0,type=0);blend=blend.blend
                    if channel=='recovery'and alternate:blend.set_duration(q['settings']['recovery_out_seconds'])
                    blend.mode=mode;blend.elapsed=blend.duration*fraction
                    models.append(dict(model=model,state={},initial=dict(channel=channel,mode=mode,fraction=fraction,alternate=alternate)))
    variants=[m['initial']for m in models];prefix_flags=collections.Counter();prefix_updates=0
    changes=[];previous=None;index=0;counts=collections.Counter();snapshots=[];max_difference=None
    for row in csv.DictReader(raw.open(newline='')):
        tick=int(row['tick'])
        if row['life_state']!='0':counts['dead_skipped']+=1;continue
        while index+1<len(actions['changes'])and actions['changes'][index+1]['tick']<=tick:index+=1
        candidates=[]
        for item in models:
            value=construct(row,actions['changes'][index],item['model'],mapping,base['source_context'],item['state'],base['cache_id'])
            candidates.append((value['payload'],json.dumps(item['model'].snapshot(),sort_keys=True,separators=(',',':'))))
        if tick<=602 and models[0]['model'].last['tick']==tick:
            flags=models[0]['model'].last['event_inputs'];prefix_flags[str(tuple(flags[k]for k in ('hand_enabled','action_active','action_ending')))]+=1;prefix_updates+=1
        equal=len(set(candidates))==1
        if not equal:max_difference=tick
        if equal!=previous:changes.append(dict(tick=tick,all_payload_and_internal_states_equal=equal));previous=equal
        if tick in(1,27,602,603,609,610,635,692,1281,1290,6570):snapshots.append(dict(tick=tick,all_equal=equal,representative=models[0]['model'].snapshot(),distinct_states=len(set(candidates))))
        if tick==635:
            B.io.require(equal,'Source model must converge before emission')
            models=models[:8]
        counts['living_rows']+=1
    B.io.require(counts['living_rows']==entry['counts']['living_rows']==5979,'Complete source history required')
    B.io.require(max_difference is not None and max_difference<635,'Unknown initial history has not converged')
    B.io.require(set(prefix_flags)=={'(True, False, False)'}and prefix_updates>=26,'Complete stable source prefix required')
    tools.check_unchanged();contexts.check_unchanged()
    B.io.require(B.pin_demo(base['source']['path'])==base['source'],'Original source changed')
    B.io.require(B.io.pin(mapping.reference['path'])==mapping.reference,'Resource map changed')
    result=dict(schema='same-generation-source-history-convergence.2000946.v1',producer=B.io.pin(__file__),source=base['source'],actor=entry['actor'],actions=entry['actions'],prior_qualification=qr,current_contexts=contexts.receipt(),current_resources=mapping.reference,raw_csv=B.io.pin(raw),counts=dict(counts),initial_context_basis='The first known source-held AK assigns category3/type15. Initial hand/action/recovery booleans are all eight extremes; they are not seeded from target Aim fields.',initial_variants=variants,stable_prefix_inputs=dict(prefix_flags),stable_prefix_updates=prefix_updates,changes=changes,last_divergent_source_tick=max_difference,selected=snapshots,admitted_emission_start_candidate=635,
        limitations='Eight Boolean seeds plus sixty partial-progress/channel cases converge before635. Source controls are constant for more than26prefix updates, saturating hand/action/grip independently of bounded initial progress. The known context change603forces recovery off within its0.1second bound. This identifies source-model scalar state; private graph allocation and native seam correctness remain separate. Opening rows remain unqualified. No DEM was written. Genuine latest-build control separately supports same-generation context/overlay carry across death; native output and cut seams remain required.',conversion_qualified=False)
    p=out/'result.json';p.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(B.io.pin(p));print('last divergent',max_difference,'changes',changes,'counts',counts)


if __name__=='__main__':main()

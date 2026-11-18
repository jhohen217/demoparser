"""Find conservative scalar warmup bounds after explicit opening phase gaps.

No DEM is written. Original unresolved phases remain excluded. The proof is
conditional on retained evaluated clip samplers, not full animation synthesis.
Raw CSVs are temporary inputs until the separately planned builder completes.
"""
import argparse
import collections
import csv
import json
from pathlib import Path
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .source_body_history_admission_v1 import HistoryAdmission


def metadata(plan):
    ref,base=B.io.document(plan['reference_plan']['path'])
    B.io.require(ref==plan['reference_plan'],'Reference plan changed')
    ref,q=B.io.document(base['overlay_qualification']['path'])
    B.io.require(ref==base['overlay_qualification'],'Overlay qualification changed')
    refs=[plan['reference_plan'],ref]
    cr,catalog=B.io.document(q['catalog']['path']);rr,rules=B.io.document(q['deploy_rules']['path'])
    B.io.require(cr==q['catalog']and rr==q['deploy_rules'],'Clip/event inputs changed');refs.extend((cr,rr));clips={}
    for expected in catalog['batches']:
        actual,value=B.io.document(expected['path']);B.io.require(actual==expected,'Clip metadata changed')
        refs.append(actual);clips.update((row['name'],row['metadata'])for row in value['clips'])
    return base,q,clips,rules,refs


def row_inputs(row,context,mapping):
    topology=bytes.fromhex(row['topology_hex'])
    payload=bytes(int(row['b'+str(i)])for i in range(int(row['payload_len'])))
    decoded=B.decode(topology,payload,context);fields={f['name']:f['raw']for f in decoded['payload']['fields']}
    samples=[(mapping.resource_name(fields[f"task{t['index']}.sample.resource_index"],context['recipe_version']),
              fields[f"task{t['index']}.sample.normalized_time_raw16"])
             for t in decoded['tasks']if t['type_id']==1]
    return fields['header'],samples,any('.aim.'in name for name in fields)


def first_known_change(actions,last_living_tick):
    changes=actions['changes'];known=next((row for row in changes if row['current_phase_available']),None)
    B.io.require(known is not None,'A known source action is required')
    B.io.require(all(row['current_phase_available']for row in changes if known['tick']<=row['tick']<=last_living_tick),
                 'This proof admits only a leading source phase gap')
    return known['tick']


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    B.fresh_directory(a.out);pr,plan=B.io.document(a.plan)
    B.io.require(plan['schema']=='opening-body-history-qualification-plan.v1','Explicit current history qualification plan required')
    source=Path(plan['source']['path']);B.io.require(B.pin_demo(source)==plan['source'],'Current source changed')
    ar,admission=B.io.document(plan['admission']['path']);B.io.require(ar==plan['admission'],'Admission changed')
    base,q,clips,rules,refs=metadata(plan);refs.extend((ar,pr))
    mapping=B.ResourceIndexMap.current();contexts=B.AimWeaponContexts.current();tools=B.Toolset()
    B.io.require(mapping.reference==plan['resource_map']and contexts.profile==plan['weapon_contexts'],
                 'Current production inputs differ')
    asset_ref,assets=B.io.document(plan['asset_qualification']['path'])
    B.io.require(asset_ref==plan['asset_qualification']and assets['exact_payloads']==1048,'Exact current asset qualification required')
    refs.append(asset_ref);a.out.mkdir();actors=[]
    for pawn in plan['selected_pawns']:
        entry=next(e for e in admission['actors']if e['actor']['pawn']==pawn)
        B.io.require(len(entry['living_episodes'])==1 and entry['living_episodes'][0]['already_alive_at_demo_opening'],
                     'One opening life with an explicit leading gap required')
        action_ref,actions=B.io.document(entry['actions']['path']);B.io.require(action_ref==entry['actions'],'Source actions changed');refs.append(action_ref)
        known_from=first_known_change(actions,entry['living_episodes'][0]['last']);raw=a.out/f'temporary-{pawn}.csv'
        subprocess.run([str(tools.tool('demo-writer')),'pose',str(source),'--entity',str(pawn),'--from','1',
            '--to',str(plan['last_tick']),'--output',str(raw)],capture_output=True,check=True,timeout=120)
        model=None;certificate=None;previous_header=None;action_index=0;ready_tick=None;witness=None;counts=collections.Counter()
        first_update=None
        with raw.open(newline='')as stream:
            for row in csv.DictReader(stream):
                if row['life_state']!='0':continue
                tick=int(row['tick']);counts['living_rows']+=1
                while action_index+1<len(actions['changes'])and actions['changes'][action_index+1]['tick']<=tick:action_index+=1
                action=actions['changes'][action_index];header,samples,has_aim=row_inputs(row,base['source_context'],mapping)
                B.io.require(previous_header is None or header>=previous_header,'Body publication header went backwards')
                published=header!=previous_header;previous_header=header
                if tick<known_from:counts['unknown_phase_prefix']+=1;continue
                B.io.require(action['current_phase_available'],'Unqualified source phase after opening')
                if not has_aim:
                    B.io.require(model is None,'An inactive Aim gap needs a separate unknown-state proof')
                    counts['inactive_aim_prefix']+=1;continue
                if not published:counts['held_rows']+=1;continue
                if model is None:
                    first_update=tick
                    model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=entry['actor']['pawn_wire'],
                        interval=base['interval'],settings=q['settings'],initial_context=contexts.cold_context(),
                        initial_hand_enabled=False,initial_action_active=False,initial_recovery_active=False)
                    certificate=HistoryAdmission(contexts,interval=base['interval'],settings=q['settings'])
                value=model.advance(tick,pawn_wire=entry['actor']['pawn_wire'],weapon=action['weapon'],kind=action['kind'],
                    phase=action['phase'],samples=samples)
                flags={k:value['event_inputs'][k]for k in ('hand_enabled','action_active','action_ending')}
                certificate.advance(tick,weapon=action['weapon'],**flags);counts['published_updates']+=1
                if certificate.ready and ready_tick is None:
                    ready_tick=tick;witness=dict(certificate=certificate.receipt(),representative=model.snapshot(),
                        event_inputs=flags,source_action=action,body_header=header)
        B.io.require(counts['living_rows']==entry['counts']['living_rows']and ready_tick is not None,
                     'Complete living coverage and a closed scalar forgetting witness required')
        actor=dict(actor=entry['actor'],actions=action_ref,first_known_source_tick=known_from,
            first_modeled_update=first_update,admitted_emission_start=ready_tick,
            life=entry['living_episodes'][0],counts=dict(counts),warmup_witness=witness,
            raw_export=B.io.pin(raw),raw_retention='Temporary source rows for the planned builder; retire after complete numeric audits and canonical reproduction evidence.')
        actors.append(actor);print('history admitted',pawn,ready_tick,witness['certificate']['known_at'],flush=True)
    tools.check_unchanged();contexts.check_unchanged()
    B.io.require(all(B.io.pin(ref['path'])==ref for ref in [*refs,mapping.reference])and B.pin_demo(source)==plan['source'],
                 'Qualification inputs changed')
    dependencies=[B.io.pin(Path(__file__).with_name(name))for name in ('source_body_history_admission_v1.py',
        'source_body_aim_values_v1.py','source_aim_overlay_values_v1.py','source_aim_context_transition_v1.py','source_aim_values_v1.py')]
    result=dict(schema='opening-body-history-qualification.v1',producer=B.io.pin(__file__),dependencies=dependencies,
        plan=pr,source=plan['source'],admission=ar,current_resources=mapping.reference,current_contexts=contexts.receipt(),
        metadata_inputs=refs,actors=actors,DEM_written=False,conversion_qualified=False,promoted=False,
        scope='Model-state forgetting over actual published updates,conditional on retained body samples and known source actions. All unresolved opening rows remain excluded. No new graph allocation,original pose accuracy,native seam,rendering or whole-converter qualification is inferred.')
    out=a.out/'result.json'
    with out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(B.io.pin(out))


if __name__=='__main__':main()

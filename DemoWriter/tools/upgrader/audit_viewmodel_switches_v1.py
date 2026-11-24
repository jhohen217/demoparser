"""Audit exact held and outgoing source state at native weapon switches.

The compact reference retains complete timing vectors, source item identities
and both generations on switch ticks. Raw field exports stay in bounded RAM.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import path_map,scalar,values_by_point
from .network_anim_timing_v1 import decode
from .numeric_report_io_v3 import document as numeric_document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import interval_from_source,timing_field
from .recorded_server_ticks_v1 import recorded_server_ticks
from .extract_legacy_action_intents_v1 import lifecycle_at
from .weapon_deletion_generation_v1 import exact_deletion
from .weapon_idle_driver_v2 import REVIEWED_BUILDS


REVIEWED_CAPTURES = {f'native-weapon-idle-control.{build}.v1': digest
                     for digest, build in REVIEWED_BUILDS.items()}


def require_weapon_generation(row,tick,events):
    handle=int(row['handle']);entity=handle&16383
    io.require(row['resolution']=='exact_handle' and row['handle_proof'] in ('entity_serial','m_hOuter'),
        'Exact held source handle required')
    same_tick={(e['kind'],e['serial'],e['class_name'])for e in events if e['tick']==tick}
    io.require(len(same_tick)<=1,'Ambiguous same-tick source weapon lifetime')
    current=lifecycle_at(events,entity,tick)
    io.require(current is not None and current['serial']==handle>>14
        and current['class_name']==row['weapon_class'],'Source handle differs from living create generation')
    return current


def ownership_role(*,pawn,active_handle,handle,state):
    owner,parent=state.get('m_hOwnerEntity'),state.get('m_hParent')
    if pawn in (owner,parent):return 'owned'
    if (handle!=active_handle and owner==parent==0xffffff
            and state.get('m_iWeaponGameplayAnimState')==1):return 'dropped_outgoing'
    raise ValueError('Active or outgoing weapon has an unexplained source ownership change')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--capture',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--from-tick',type=int,required=True);p.add_argument('--to-tick',type=int,required=True)
    p.add_argument('--allow-deleted-predecessor',action='store_true',help='Record exact same-tick deletion evidence; never synthesize current fields for the deleted weapon')
    args=p.parse_args(argv);fresh_directory(args.out)
    capture_ref,capture=numeric_document(args.capture)
    schema = capture['schema']
    io.require((schema == 'native-weapon-idle-control.2000943.v1' or schema in REVIEWED_CAPTURES)
        and capture['owned_process_closed'] and capture['process_exit_code']==0
        and capture['owned_record_retired'] and capture['runtime_unchanged'],'Closed owned control required')
    if schema in REVIEWED_CAPTURES:
        io.require(capture['modules']['client.dll']['sha256']==REVIEWED_CAPTURES[schema] and capture['frames_saved']==0,
                   'Exact loaded client build and frame-free control required')
    source=capture['recorded_demo'];io.require(pin_demo(source['path'])==source,'Recorded source changed')
    classes,packets=class_and_packet_index(source['path'])
    first,last=args.from_tick,args.to_tick
    io.require(0<=first<=last and last-first<=2048 and set(range(first,last+1))<=set(packets),
               'Bounded dense source interval required')
    args.out.mkdir();tools=Toolset();timeline=args.out/'weapon-timeline.csv'
    subprocess.run([str(tools.tool('demo-writer')),'weapon-timeline',source['path'],'--output',str(timeline)],
        check=True,capture_output=True,timeout=120)
    raw_life=subprocess.check_output([str(tools.tool('inspect-entity-events')),source['path']],timeout=120)
    io.require(len(raw_life)<=32*1024**2,'Bounded source lifetime inventory required')
    life={}
    for event in json.loads(raw_life):life.setdefault(event['entity'],[]).append(event)
    pawn=capture['local_player']['pawn_wire_handle'];pawn_index=pawn&16383
    changes=[r for r in csv.DictReader(timeline.open()) if int(r['pawn_entity'])==pawn_index]
    def held(tick):
        candidates=[r for r in changes if int(r['tick'])<=tick]
        io.require(candidates,'Source hold is unknown');row=candidates[-1]
        require_weapon_generation(row,tick,life.get(int(row['handle'])&16383,[]))
        return row
    entries={};by_tick={};deleted={}
    for tick in range(first,last+1):
        current,previous=held(tick),held(tick-1)
        active=int(current['handle']);old=int(previous['handle'])
        by_tick[tick]=dict(active_handle=active,outgoing_handle=old if active!=old else None)
        if active!=old:
            prior=lifecycle_at(life.get(old&16383,[]),old&16383,tick-1)
            current_old=lifecycle_at(life.get(old&16383,[]),old&16383,tick)
            if current_old is None or current_old['serial']!=old>>14:
                io.require(args.allow_deleted_predecessor,'Deleted outgoing operand requires explicit deletion support')
                io.require(prior is not None and prior['serial']==old>>14,'Exact previous weapon generation required')
                deleted[tick]=dict(handle=old,**exact_deletion(life[old&16383],prior,tick))
        for row in (current,previous):
            h=int(row['handle']);discovery_tick=tick-1 if tick in deleted and h==old else tick
            entries.setdefault(h,dict(row,discovery_tick=discovery_tick))
    def query(tick,handle,cls,paths):
        return dict(tick=tick,entity_id=handle&16383,serial=handle>>14,class_id=cls,field_paths=paths)
    batch=args.out/'batch-query.json'
    def audit(queries):
        batch.write_text(json.dumps(dict(queries=queries)))
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(batch)],timeout=120)
        io.require(len(raw)<=32*1024**2,'Bounded source switch export required')
        return json.loads(raw)
    discovery=audit([query(r['discovery_tick'],h,classes[r['weapon_class']],[]) for h,r in entries.items()])
    wanted=('m_iClip1','m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTimestamp',
        'm_flWeaponActionPlaybackRate','m_bInReload','m_bIsInStealthReload','m_iItemDefinitionIndex',
        'm_nSubclassID','m_hOwnerEntity','m_hParent','m_nDeployTick','m_fLastShotTime',
        'm_ePlayerFireEventAttackType','m_nNextPrimaryAttackTick','m_flNextPrimaryAttackTickRatio',
        'm_nNextSecondaryAttackTick','m_flNextSecondaryAttackTickRatio','m_flTimeSilencerSwitchComplete',
        'm_bPinPulled','m_fThrowTime','m_flThrowStrength','m_bRedraw','m_bIsHeldByPlayer','m_bStartedArming','m_fArmedTime','m_bBombPlacedAnimation','m_hModel','m_zoomLevel')
    paths={cls:path_map([r for r in discovery if r['class_id']==cls],wanted)
           for cls in {classes[e['weapon_class']] for e in entries.values()}}
    required={'m_iWeaponGameplayAnimState','m_flWeaponActionPlaybackRate','m_iItemDefinitionIndex'}
    io.require(all(required<=set(m) for m in paths.values()),'Source weapon action/item fields required')
    pawn_class,timing=timing_field(source['path'])
    pawn_fields=path_map(audit([query(first,pawn,pawn_class,[])]),
        ('m_hActiveWeapon','m_bIsScoped','m_bIsLookingAtWeapon','m_bIsHoldingLookAtWeapon'))
    io.require('m_hActiveWeapon' in pawn_fields,'Source active handle field required')
    queries=[]
    for tick,point in by_tick.items():
        queries.append(query(tick,pawn,pawn_class,[timing+[i] for i in range(64)]+list(pawn_fields.values())))
        for handle in set([point['active_handle']]+([point['outgoing_handle']] if point['outgoing_handle'] else [])):
            cls=classes[entries[handle]['weapon_class']]
            field_tick=tick-1 if tick in deleted and handle==point['outgoing_handle']else tick
            queries.append(query(field_tick,handle,cls,list(paths[cls].values())))
    timings={t:{} for t in by_tick};weapons={};active={};pawn_states={t:{}for t in by_tick}
    for offset in range(0,len(queries),512):
        rows=audit(queries[offset:offset+512])
        for row in rows:
            if row['entity_id']!=pawn_index or row['value']=='<absent/default>':continue
            field=next((name for name,path in pawn_fields.items()if path==row['field_path']),None)
            if field:
                pawn_states[row['tick']][field]=scalar(row['value'])
                if field=='m_hActiveWeapon':active[row['tick']]=scalar(row['value'])
            else:timings[row['tick']][row['field_path'][-1]]=scalar(row['value'])
        for cls,mapping in paths.items():
            weapons.update(values_by_point([r for r in rows if r['class_id']==cls],mapping))
    samples=[];server_ticks=recorded_server_ticks(source['path'])
    for tick,point in by_tick.items():
        io.require(active[tick]==point['active_handle'],'Source active snapshot disagrees with held timeline')
        values=timings[tick];io.require(sorted(values)==list(range(len(values))),'Contiguous native vector required')
        raw=bytes(values[i] for i in range(len(values)));document=decode(raw)
        io.require(document['padding_bits']<8,'Full native vector required')
        observed={}
        for handle in set([point['active_handle']]+([point['outgoing_handle']] if point['outgoing_handle'] else [])):
            if tick in deleted and handle==point['outgoing_handle']:continue
            cls=classes[entries[handle]['weapon_class']];state=weapons[tick,handle&16383,handle>>14]
            state=dict(state,ownership_role=ownership_role(pawn=pawn,active_handle=point['active_handle'],
                handle=handle,state=state))
            observed[str(handle)]=state
        sample=dict(tick=tick,recorded_server_tick=server_ticks[tick],**point,
                            pawn_state=pawn_states[tick],weapon_states=observed,native_hex=raw.hex())
        if tick in deleted:
            h=point['outgoing_handle'];before=weapons[tick-1,h&16383,h>>14]
            io.require(pawn in(before.get('m_hOwnerEntity'),before.get('m_hParent')),'Deleted weapon was not previously owned by source pawn')
            sample['deleted_outgoing']=dict(deleted[tick],last_live_fields=before)
        samples.append(sample)
    tools.check_unchanged();io.require(pin_demo(source['path'])==source,'Source changed during switch audit')
    io.ordinary_path(batch,(args.out,))
    subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:SWITCH_BATCH_QUERY -ErrorAction Stop'],
        env={**os.environ,'SWITCH_BATCH_QUERY':str(batch)},check=True,capture_output=True)
    result=dict(schema='native-viewmodel-switch-reference.v1',producer=io.pin(__file__),capture=capture_ref,
        source=source,pawn_identity=dict(index=pawn_index,class_id=pawn_class,serial=pawn>>14),
        weapons=entries,timeline=io.pin(timeline),interval=interval_from_source(source['path']),
        window=[first,last],samples=samples,full_raw_field_export_retained=False,frames_saved=0,
        source_unchanged=True,source_lifetime_generation_verified=True,toolset=tools.receipt(),conversion_qualified=False)
    if args.allow_deleted_predecessor:
        result.update(schema='native-viewmodel-deletion-switch-reference.v1',
            deleted_current_snapshots_synthesized=False,verified_deleted_predecessors=len(deleted),
            deletion_validator=io.pin(Path(__file__).with_name('weapon_deletion_generation_v1.py')))
    (args.out/'reference.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(samples=len(samples),switches=[s['tick'] for s in samples if s['outgoing_handle']])))


if __name__=='__main__':main()

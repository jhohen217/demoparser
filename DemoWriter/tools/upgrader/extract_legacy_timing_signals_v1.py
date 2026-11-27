"""Bind every original r22 pawn/held-weapon snapshot into compact timing inputs.

Source fields are audited in bounded batches. Sparse records are independently
expanded and hashed against every observed snapshot before they are retained.
Unknown/default values remain explicit; no current-build timing is invented.
"""
import argparse
import bisect
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess
from contextlib import closing, nullcontext
from itertools import groupby

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import actual_clocks,path_map,scalar,lifecycle_at,serializer_paths
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .stream_entity_audit_v1 import read_json_lines,run,write_query_groups
from .timing_signal_deltas_v1 import SignalDeltas,canonical_sample,expand_signals


PAWN=('m_hController','m_hActiveWeapon','m_iHealth','m_lifeState','m_bIsScoped',
      'm_bIsLookingAtWeapon','m_bIsHoldingLookAtWeapon')
REQUIRED_PAWN=('m_hController','m_hActiveWeapon','m_iHealth','m_lifeState')
WEAPON=('m_hOuter','m_hOwnerEntity','m_hParent','m_iItemDefinitionIndex','m_nSubclassID',
    'm_iClip1','m_bInReload','m_bReloadVisuallyComplete','m_bBurstMode','m_bSilencerOn',
    'm_weaponMode','m_zoomLevel','m_hSequence','m_flSeqStartTime','m_fLastShotTime',
    'm_ePlayerFireEventAttackType','m_nNextPrimaryAttackTick','m_flNextPrimaryAttackTickRatio',
    'm_nNextSecondaryAttackTick','m_flNextSecondaryAttackTickRatio','m_flTimeSilencerSwitchComplete',
    'm_bPinPulled','m_fThrowTime','m_flThrowStrength','m_bRedraw','m_bStartedArming','m_fArmedTime','m_bBombPlacedAnimation')
REQUIRED_WEAPON=('m_hOuter','m_hOwnerEntity','m_hParent','m_iItemDefinitionIndex')

SOURCE_TIMING_JSON_LIMIT=32*1024**2


def role(handle,pawn,weapon,pawn_wire):
    alive=(pawn.get('m_iHealth') or 0)>0 and pawn.get('m_lifeState')==0
    if handle==0xffffff:return 'live_no_weapon' if alive else 'dead_no_weapon'
    owned=weapon is not None and pawn_wire in (weapon.get('m_hOwnerEntity'),weapon.get('m_hParent'))
    return ('live_owned' if alive else 'dead_owned') if owned else 'active_detached'


def main(argv=None, *, expected_field_paths=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--intents',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--resident-auditor',type=Path,help='Use the single-pass resident-field reader')
    p.add_argument('--resident-auditor-sha256')
    args=p.parse_args(argv);fresh_directory(args.out)
    io.require(bool(args.resident_auditor)==bool(args.resident_auditor_sha256),
        'Resident auditor path and digest must be supplied together')
    resident_auditor=io.pin(args.resident_auditor) if args.resident_auditor else None
    if resident_auditor:
        io.require(resident_auditor['sha256']==args.resident_auditor_sha256.upper(), 'Resident auditor changed')
    ref,source=io.document(args.intents,maximum=SOURCE_TIMING_JSON_LIMIT)
    schema_reader=source.get('extra_tools',{}).get('schema_reader')
    if schema_reader:
        io.require(io.pin(schema_reader['path'])==schema_reader,'Source serializer reader changed')
    io.require(source['schema']=='legacy-source-action-intents.v1'
        and pin_demo(source['source']['path'])==source['source'] and not source['unresolved_hold_generations'],
        'Unchanged exact-generation original inputs required')
    origin,clocks,checkpoints=actual_clocks(source['source']['path'])
    io.require(origin==source['origin'] and checkpoints==source['checkpoints'],'Original packet clocks differ')
    ticks=sorted(clocks);classes,_=class_and_packet_index(source['source']['path'])
    actors={r['pawn_wire']:r for r in source['roster']}
    holds=collections.defaultdict(list);generations={}
    for h in source['hold_intervals']:
        io.require(h['pawn_wire'] in actors,'A new pawn generation needs explicit actor identity binding')
        holds[h['pawn_wire']].append(h)
        if h['weapon_generation']:
            g=h['weapon_generation'];entry={k:g[k] for k in ('entity','serial','class_id','class_name')}
            io.require(h['handle']==g['entity']|(g['serial']<<14),'Original weapon handle projection differs')
            io.require(h['handle'] not in generations or generations[h['handle']]==entry,'Weapon generation changed class')
            generations[h['handle']]=entry
    io.require(set(holds)==set(actors),'Every source actor needs at least one hold interval')
    actor_spans={}
    for wire,intervals in holds.items():
        intervals.sort(key=lambda h:h['start'])
        io.require(intervals and all(a['end']+1==b['start'] for a,b in zip(intervals,intervals[1:])),
                   'Every original actor needs a contiguous hold timeline')
        first_t=actors[wire].get('first_tick',intervals[0]['start'])
        last_t=actors[wire].get('last_tick',intervals[-1]['end'])
        io.require(intervals[0]['start']==first_t and intervals[-1]['end']==last_t,
                   'Actor hold intervals must cover the actor lifetime')
        s_idx=bisect.bisect_left(ticks,first_t)
        e_idx=bisect.bisect_right(ticks,last_t)
        io.require(s_idx<e_idx and ticks[s_idx]==first_t and ticks[e_idx-1]==last_t,
                   'Actor span boundaries must lie on observed packets')
        actor_spans[wire]=ticks[s_idx:e_idx]
    args.out.mkdir();tools=Toolset();batch_query=args.out/'batch-query.json';audit_batches=0
    life_raw=subprocess.check_output([str(tools.tool('inspect-entity-events')),source['source']['path']],timeout=180)
    io.require(len(life_raw)<=32*1024**2,'Bounded original lifecycle index required')
    life_by_entity=collections.defaultdict(list)
    for event in json.loads(life_raw):life_by_entity[event['entity']].append(event)
    del life_raw
    def request(tick,entity,serial,cls,paths):
        return dict(tick=tick,entity_id=entity,serial=serial,class_id=cls,field_paths=paths)
    def audit(queries):
        nonlocal audit_batches
        if not queries:return []
        batch_query.write_text(json.dumps(dict(queries=queries)))
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['source']['path'],str(batch_query)],timeout=180)
        io.require(len(raw)<=32*1024**2,'Bounded original timing-field batch required');audit_batches+=1
        return json.loads(raw)
    discoveries={}
    for wire,intervals in holds.items():
        for h in intervals:
            if h['weapon_generation']:
                g=h['weapon_generation'];discoveries.setdefault(g['class_id'],request(h['start'],g['entity'],g['serial'],g['class_id'],[]))
    if schema_reader:
        class_names={cls:name for name,cls in classes.items()}
        maps={cls:serializer_paths(schema_reader['path'],source['source']['path'],class_names[cls],WEAPON)
              for cls in discoveries}
        io.require(all(set(REQUIRED_WEAPON)<=set(paths) for paths in maps.values()),
                   'Source weapon ownership and identity serializer fields are absent')
    else:
        rows=audit(list(discoveries.values()))
        maps={cls:path_map([r for r in rows if r['class_id']==cls],WEAPON) for cls in discoveries}
        io.require(all(set(REQUIRED_WEAPON)<=set(paths) for paths in maps.values()),
                   'Source weapon ownership and identity serializer fields are absent')
    if 'CC4'in classes and classes['CC4']in maps:
        io.require('m_bBombPlacedAnimation'in maps[classes['CC4']],'Source C4 placement field is absent')
    pawn_class=classes['CCSPlayerPawn']
    one=next((a for a in actors.values() if actor_spans[a['pawn_wire']][0]==ticks[0]),next(iter(actors.values())))
    one_tick=actor_spans[one['pawn_wire']][0]
    opening_pawn=audit([request(one_tick,one['pawn'],one['pawn_wire']>>14,pawn_class,[])])
    pm=path_map(opening_pawn,PAWN)
    optional=('m_fSwitchedHandednessTime',)
    if expected_field_paths is None or optional[0] in expected_field_paths['pawn']:
        pm.update(serializer_paths(schema_reader['path'],source['source']['path'],'CCSPlayerPawn',optional)
                  if schema_reader else path_map(opening_pawn,optional))
    io.require(set(REQUIRED_PAWN)<=set(pm),'Original pawn timing flags are absent')
    source_field_paths=dict(pawn=pm,weapons={str(k):v for k,v in maps.items()})
    io.require(expected_field_paths is None or source_field_paths==expected_field_paths,
               'Rebuilt timing field paths differ from the verified extraction')
    decoders={cls:{tuple(path):name for name,path in mapping.items()} for cls,mapping in maps.items()}
    decoders[pawn_class]={tuple(path):name for name,path in pm.items()}
    encoders={wire:SignalDeltas() for wire in actors}
    roles=collections.Counter();unknown=collections.Counter();controller_links=collections.Counter()
    controller_conflicts=[];controller_conflict_count=0;snapshots=0;departures=collections.Counter()
    batch_size=128

    def plans():
        cursor=dict.fromkeys(actors,0)
        for offset in range(0,len(ticks),batch_size):
            selected=ticks[offset:offset+batch_size];queries={};active={};outgoing={}
            for tick in selected:
                for wire,actor in actors.items():
                    a_ticks=actor_spans[wire]
                    if not a_ticks[0]<=tick<=a_ticks[-1]:continue
                    while holds[wire][cursor[wire]]['end']<tick:cursor[wire]+=1
                    h=holds[wire][cursor[wire]];active[tick,wire]=h
                    key=(tick,actor['pawn'],wire>>14,pawn_class)
                    queries[key]=request(*key,list(pm.values()))
                    if h['weapon_generation']:
                        g=h['weapon_generation'];key=(tick,g['entity'],g['serial'],g['class_id'])
                        queries[key]=request(*key,list(maps[g['class_id']].values()))
                    if tick==h['start'] and cursor[wire]>0:
                        previous=holds[wire][cursor[wire]-1]
                        if previous['weapon_generation']:
                            old=previous['weapon_generation'];resident=lifecycle_at(life_by_entity[old['entity']],old['entity'],tick)
                            present=resident is not None and all(resident[k]==old[k] for k in ('class_id','serial'))
                            outgoing[tick,wire]=dict(handle=previous['handle'],generation=old,present=present)
                            if present:
                                key=(tick,old['entity'],old['serial'],old['class_id'])
                                queries[key]=request(*key,list(maps[old['class_id']].values()))
            yield selected,queries,active,outgoing

    stream_query=args.out/'resident-query.jsonl'
    if resident_auditor:
        with stream_query.open('x',encoding='utf-8') as query_stream:
            write_query_groups(query_stream,(q for _,queries,_,_ in plans() for q in queries.values()))
    def row_batches(reader):
        if reader is None:
            for selected,queries,active,outgoing in plans():
                yield selected,active,outgoing,audit(list(queries.values()))
        else:
            batches={tick:offset//batch_size for offset,tick in enumerate(ticks)}
            for expected,((selected,_,active,outgoing),(actual,rows)) in enumerate(
                zip(plans(),groupby(reader,key=lambda row:batches[row['tick']]),strict=True)):
                io.require(actual==expected,'Resident stream skipped or reordered a packet batch')
                yield selected,active,outgoing,rows

    def accept_batch(selected,active,outgoing,rows):
        nonlocal controller_conflict_count,snapshots
        points=collections.defaultdict(dict)
        for row in rows:
            value=None if row['value']=='<absent/default>' else scalar(row['value'])
            name=decoders[row['class_id']][tuple(row['field_path'])]
            points[row['tick'],row['entity_id'],row['serial'],row['class_id']][name]=value
            if value is None:unknown[row['class_id'],name]+=1
        for tick in selected:
            for wire,actor in actors.items():
                if (tick,wire) not in active:continue
                h=active[tick,wire];pawn=points[tick,actor['pawn'],wire>>14,pawn_class]
                io.require(set(REQUIRED_PAWN)<=set(pawn) and pawn['m_hActiveWeapon']==h['handle'],
                           'Original resident active handle differs from reconciled holds')
                expected_controller=actor['controller']|(actor['controller_serial']<<14)
                actual_ctrl=pawn.get('m_hController')
                if actual_ctrl==expected_controller:controller_links['current_verified']+=1
                elif actual_ctrl in (0xffffff,None) and pawn.get('m_lifeState')!=0:
                    controller_links['dead_released']+=1
                else:
                    controller_links['conflict']+=1;controller_conflict_count+=1
                    if len(controller_conflicts)<32:
                        controller_conflicts.append(dict(tick=tick,pawn=actor['pawn'],actual=actual_ctrl,expected=expected_controller))
                weapon=None
                if h['weapon_generation']:
                    g=h['weapon_generation'];weapon=points[tick,g['entity'],g['serial'],g['class_id']]
                    io.require(set(REQUIRED_WEAPON)<=set(weapon),'Original weapon snapshot is incomplete')
                    io.require(weapon.get('m_hOuter') in (None,h['handle']),'Original weapon self handle differs')
                roles[role(h['handle'],pawn,weapon,wire)]+=1
                encoder=encoders[wire];previous_state=encoder.weapon;previous_tick=encoder.last_tick
                record=encoder.observe(tick,h['handle'],pawn,weapon);snapshots+=1
                if (tick,wire) in outgoing:
                    departure=outgoing[tick,wire];old=departure['generation']
                    if departure['present']:
                        state=points[tick,old['entity'],old['serial'],old['class_id']]
                        owned=wire in (state.get('m_hOwnerEntity'),state.get('m_hParent'))
                        status='owned' if owned else ('detached' if state.get('m_hOwnerEntity')==state.get('m_hParent')==0xffffff else 'transferred')
                        departure.update(fields=state,field_tick=tick,role=status)
                    else:departure.update(fields=previous_state,field_tick=previous_tick,role='deleted_predecessor')
                    io.require(record is not None and 'handle' in record,'Departure has no matching active-handle change')
                    record['outgoing']=departure;departures[departure['role']]+=1
    context=(closing(run([str(args.resident_auditor),source['source']['path'],str(stream_query)],
        args.out/'resident-audit.log',timeout=900,decode=read_json_lines)) if resident_auditor else nullcontext())
    audited=0
    with context as reader:
        for batch,(selected,active,outgoing,rows) in enumerate(row_batches(reader),1):
            accept_batch(selected,active,outgoing,rows);audited+=len(selected)
            if batch%12==0:print(json.dumps(dict(audited_packet_ticks=audited)),flush=True)
    io.require(audited==len(ticks),'Resident timing extraction ended before the last packet')
    if resident_auditor:
        io.require(io.pin(args.resident_auditor)==resident_auditor,'Resident auditor changed')
        audit_batches+=1
    outputs=[]
    for wire,encoder in encoders.items():
        a_ticks=actor_spans[wire]
        digest=hashlib.sha256()
        for sample in expand_signals(encoder.records,a_ticks):
            digest.update(canonical_sample(sample['tick'],sample['handle'],sample['pawn'],sample['weapon']))
        io.require(digest.digest()==encoder.digest.digest(),'Sparse source signal roundtrip differs')
        actor=actors[wire];data=dict(schema='legacy-actor-timing-signals.v1',actor=actor,
            first_tick=a_ticks[0],last_tick=a_ticks[-1],
            changes=encoder.records,observed_samples=encoder.samples,source_digest=encoder.digest.hexdigest().upper())
        raw=(json.dumps(data,indent=2)+'\n').encode()
        io.require(len(raw)<=SOURCE_TIMING_JSON_LIMIT,'Bounded actor signal file required')
        path=args.out/(str(actor['pawn'])+'-'+str(wire>>14)+'.json');path.write_bytes(raw)
        outputs.append(dict(actor=actor,first_tick=a_ticks[0],last_tick=a_ticks[-1],signals=io.pin(path),
                            observed_samples=encoder.samples,change_records=len(encoder.records),
                            source_digest=data['source_digest']))
    tools.check_unchanged();io.require(pin_demo(source['source']['path'])==source['source'],'Original changed')
    if schema_reader:
        io.require(io.pin(schema_reader['path'])==schema_reader,'Source serializer reader changed')
    for query_path in (batch_query,stream_query) if resident_auditor else (batch_query,):
        io.ordinary_path(query_path,(args.out,))
        subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:TIMING_SIGNAL_QUERY -ErrorAction Stop'],
            env={**os.environ,'TIMING_SIGNAL_QUERY':str(query_path)},check=True,capture_output=True)
    result=dict(schema='legacy-timing-signals.v1',producer=io.pin(__file__),intents=ref,source=source['source'],
        origin=origin,interval=source['interval'],observed_ticks=ticks,checkpoints=checkpoints,actors=outputs,
        source_field_paths=source_field_paths,
        weapon_generations={str(k):v for k,v in generations.items()},snapshot_count=snapshots,
        roles=dict(roles),controller_links=dict(controller_links),controller_conflict_count=controller_conflict_count,
        controller_conflicts_sample=controller_conflicts,departures=dict(departures),
        absent_default_values=[dict(class_id=cls,field=name,snapshots=count) for (cls,name),count in sorted(unknown.items())],
        packet_gaps=[dict(previous=a,next=b) for a,b in zip(ticks,ticks[1:]) if b!=a+1],
        toolset=tools.receipt(),audit_batches=audit_batches,sparse_roundtrip_exact=True,
        full_raw_field_exports_retained=False,batch_query_removed=not batch_query.exists(),
        source_unchanged=True,native_execution=False,conversion_qualified=False,promoted=False,
        dependencies=[io.pin(Path(__file__).with_name(n)) for n in ('timing_signal_deltas_v1.py','extract_legacy_action_intents_v1.py')])
    if resident_auditor:
        result.update(resident_auditor=resident_auditor,stream_query_removed=not stream_query.exists())
    if schema_reader:result['schema_reader']=schema_reader
    manifest=args.out/'signals.json';encoded=(json.dumps(result,indent=2)+'\n').encode()
    io.require(len(encoded)<=SOURCE_TIMING_JSON_LIMIT,'Bounded source timing manifest required');manifest.write_bytes(encoded)
    print(json.dumps(dict(manifest=io.pin(manifest),snapshots=snapshots,roles=dict(roles),
                         change_records=sum(x['change_records'] for x in outputs),controller_conflicts=controller_conflict_count,
                         controller_links=dict(controller_links),departures=dict(departures))))


if __name__=='__main__':main()

"""Collect bounded action signals and native timing from one owned control.

Full field exports stay in memory. The retained reference has only the source
events, exact identities, selected weapon state and complete timing vectors.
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
from .external_cs2_upgrader_v1 import source_weapon_events
from .network_anim_timing_v1 import decode
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import interval_from_source, timing_field


def scalar(value):
    if value == 'Bool(true)': return True
    if value == 'Bool(false)': return False
    if value.startswith(('U32(', 'I32(')) and value.endswith(')'): return int(value[4:-1])
    if value.startswith('F32(') and value.endswith(')'): return float(value[4:-1])
    raise ValueError('Unqualified typed source action field: '+value)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--capture',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--after-reload',type=int,default=210)
    parser.add_argument('--from-tick',type=int,help='Include an observed draw before the action window')
    args=parser.parse_args(argv);fresh_directory(args.out)
    capture_ref,capture=io.document(args.capture)
    io.require(capture['schema']=='native-weapon-idle-control.2000943.v1'
               and capture['owned_process_closed'] and capture['process_exit_code']==0
               and capture['owned_record_retired'] and capture['runtime_unchanged']
               and len(capture['requested_weapons'])==1,
               'A closed single-weapon genuine control required')
    source=capture['recorded_demo'];io.require(pin_demo(source['path'])==source,'Recorded source changed')
    events=[e for e in source_weapon_events.read_events(Path(source['path']))
            if e['name'] in ('weapon_fire','weapon_reload')]
    fires=[e for e in events if e['name']=='weapon_fire'];reloads=[e for e in events if e['name']=='weapon_reload']
    io.require(fires and len(reloads)==1 and 1<=args.after_reload<=512,
               'One bounded fire/reload control window required')
    classes,packets=class_and_packet_index(source['path'])
    first=(fires[0]['tick']-5 if args.from_tick is None else args.from_tick)
    last=min(reloads[0]['tick']+args.after_reload,packets[-1])
    io.require(0<=last-first<=2048 and set(range(first,last+1))<=set(packets),
               'Every control tick must have an actual source packet')
    args.out.mkdir();tools=Toolset();timeline=args.out/'weapon-timeline.csv'
    subprocess.run([str(tools.tool('demo-writer')),'weapon-timeline',source['path'],
                    '--output',str(timeline)],check=True,capture_output=True,timeout=120)
    pawn=capture['local_player']['pawn_wire_handle'];pawn_index=pawn&16383
    with timeline.open() as stream:
        changes=[row for row in csv.DictReader(stream) if int(row['pawn_entity'])==pawn_index]
    held=[row for row in changes if int(row['tick'])<=first][-1]
    io.require(not any(first<int(row['tick'])<=last and row['handle']!=held['handle'] for row in changes)
               and held['resolution']=='exact_handle' and held['handle_proof']=='entity_serial',
               'The action control must keep one exact weapon generation')
    handle=int(held['handle']);class_id=classes[held['weapon_class']]
    query=args.out/'discovery-query.json'
    query.write_text(json.dumps(dict(queries=[dict(tick=first,entity_id=handle&16383,
        serial=handle>>14,class_id=class_id,field_paths=[])])))
    def audit(path):
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(path)],timeout=120)
        io.require(len(raw)<=32*1024**2,'Bounded action reference export required')
        return json.loads(raw)
    discovery=audit(query)
    wanted=('m_iClip1','m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTimestamp',
            'm_bInReload','m_bIsInStealthReload','m_flWeaponActionPlaybackRate')
    selected={name:[row for row in discovery if row['field_name'].endswith('.'+name)] for name in wanted}
    io.require(all(len(rows)==1 for rows in selected.values()),'Unique resident control fields required')
    paths={name:rows[0]['field_path'] for name,rows in selected.items()}
    pawn_class,timing=timing_field(source['path'])
    queries=[q
        for tick in range(first,last+1) for q in (
            dict(tick=tick,entity_id=pawn_index,serial=pawn>>14,class_id=pawn_class,
                 field_paths=[timing+[i] for i in range(64)]),
            dict(tick=tick,entity_id=handle&16383,serial=handle>>14,class_id=class_id,
                 field_paths=list(paths.values())))]
    query=args.out/'queries.json';query.write_text(json.dumps(dict(queries=queries)))
    by_tick={tick:dict(timing={},source={}) for tick in range(first,last+1)}
    names={tuple(path):name for name,path in paths.items()}
    # Bounded batches avoid allocating a full raw field export for a longer
    # draw-to-reload reference. Only selected values survive each batch.
    batch_query=args.out/'batch-query.json';batches=0
    for offset in range(0,len(queries),512):
        batch_query.write_text(json.dumps(dict(queries=queries[offset:offset+512])))
        for row in audit(batch_query):
            if row['value']=='<absent/default>':continue
            point=by_tick[row['tick']]
            if row['entity_id']==pawn_index:
                point['timing'][row['field_path'][-1]]=scalar(row['value'])
            else:point['source'][names[tuple(row['field_path'])]]=scalar(row['value'])
        batches+=1
    samples=[]
    for tick,point in by_tick.items():
        values=point['timing'];io.require(sorted(values)==list(range(len(values))),
                                        'Contiguous native timing vector required')
        raw=bytes(values[i] for i in range(len(values)));document=decode(raw)
        io.require(document['padding_bits']<8 and set(point['source'])==set(wanted),
                   'Complete timing vector and source signal set required')
        samples.append(dict(tick=tick,source=point['source'],native_hex=raw.hex()))
    io.require(pin_demo(source['path'])==source,'Recorded source changed during audit')
    io.ordinary_path(batch_query,(args.out,))
    subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:ACTION_BATCH_QUERY -ErrorAction Stop'],
        env={**os.environ,'ACTION_BATCH_QUERY':str(batch_query)},check=True,capture_output=True)
    result=dict(schema='native-viewmodel-action-reference.v1',producer=io.pin(__file__),
        capture=capture_ref,source=source,source_weapon=held,source_events=events,
        pawn_identity=dict(index=pawn_index,class_id=pawn_class,serial=pawn>>14),
        timing_path=timing,weapon_class_id=class_id,weapon_field_paths=paths,
        interval=interval_from_source(source['path']),timeline=io.pin(timeline),query=io.pin(query),
        toolset=tools.receipt(),samples=samples,raw_audit_batches=batches,
        source_unchanged=pin_demo(source['path'])==source,full_raw_field_export_retained=False,
        frames_saved=0,conversion_qualified=False)
    (args.out/'reference.json').write_text(json.dumps(result,indent=2)+'\n')
    states=[]
    for sample in samples:
        state=(sample['source']['m_iWeaponGameplayAnimState'],sample['source']['m_bIsInStealthReload'])
        if not states or states[-1]['state']!=state:
            states.append(dict(tick=sample['tick'],state=state))
    print(json.dumps(dict(samples=len(samples),window=[first,last],states=states,source_unchanged=result['source_unchanged'])))


if __name__=='__main__':main()

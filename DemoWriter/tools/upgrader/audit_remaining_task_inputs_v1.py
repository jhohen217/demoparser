"""Bind remaining displayed seams to their actual sampled packet recipes.

Read-only diagnostic: every exported payload matches an observed resident wire
vector and round-trips in full. A sampled history endpoint is not the graph's
generation timestamp. No blend/clip/angle/opaque value is synthesized here.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .task_resource_index_map_v2 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode


def endpoint_labels(phase,clock):
    sampler=phase['body_sampler'];endpoints=sampler['endpoints']
    io.require(endpoints and len(endpoints)<=2 and all(t in clock for t in endpoints),
               'Every actual body-history endpoint must have an exact packet clock')
    io.require(sampler['effective_time']==sampler['requested_time']-sampler['delay_seconds'],
               'Observed body sampler delay changed')
    return dict(displayed_label=phase['label'],observed_time=phase['observed_time'],
        sampler=dict(sampler),sampled_packet_labels=[clock[t]for t in endpoints],
        source_scene_packet_labels=phase['source_scene_sample']['original_source_labels'],
        graph_generation_time_qualified=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('comparison','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);rr,comparison=document(args.comparison)
    pr,phase=document(comparison['phase_audit']['path']);er,epochs=document(phase['recipe_epochs']['path'])
    nr,native=document(phase['observation']['path'])
    io.require(pr==comparison['phase_audit'] and er==phase['recipe_epochs'] and nr==phase['observation']==epochs['observation']
        and phase['native_demo']==epochs['source']==native['demo'] and native['owned_process_closed'] and native['process_exit_code']==0,
        'Exact closed C5 phase, resident recipe and comparison chain required')
    candidate=native['demo'];io.require(pin_demo(candidate['path'])==candidate,'Candidate changed')
    first={};resident={};clock={}
    for row in phase['rows']:first.setdefault(row['label'],row)
    for w in native['running_windows']:
        for row in w['rows']:resident.setdefault(row['demo_label'],row)
    for row in epochs['rows']:
        io.require(row['resident_identity_binding_unambiguous'],'Unambiguous existing resident recipe binding required')
        for label,tick in zip(row['matched_packet_labels'],row['matched_packet_server_ticks'],strict=True):
            io.require(tick not in clock or clock[tick]==label,'Conflicting recorded packet clock')
            clock[tick]=label
    targets=[]
    for measured in comparison['rows']:
        if measured['classification']not in('uncovered_reference_group','outside_observer_time_envelope'):continue
        a,b=measured['previous_demo_label'],measured['demo_label']
        targets.append(dict(pair=[a,b],classification=measured['classification'],
            before=endpoint_labels(first[a],clock),after=endpoint_labels(first[b],clock)))
    io.require(len(targets)==6,'All six remaining pairs required')
    labels=sorted(resident);io.require(labels==list(range(428,460)),'Complete original32-label native window required')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,));export=args.out.with_suffix('.temporary.csv')
    io.require(not export.exists(),'Fresh temporary recipe export required')
    tools=Toolset();mapping=ResourceIndexMap.current()
    actors={(r['pawn'],r['pawn_wire_handle'])for r in resident.values()};io.require(len(actors)==1,'One exact observed pawn generation required')
    pawn,handle=next(iter(actors));command=[str(tools.tool('demo-writer')),'pose',candidate['path'],'--entity',str(pawn),
        '--from',str(labels[0]),'--to',str(labels[-1]),'--output',str(export)]
    subprocess.run(command,check=True,capture_output=True,timeout=180)
    with export.open(newline='',encoding='utf8')as stream:rows=list(csv.DictReader(stream))
    io.require([int(r['tick'])for r in rows]==labels,'Every original packet recipe required')
    decoded=[]
    for row in rows:
        label=int(row['tick']);observed=resident[label]['graph_fields']['_observed_recipe_wire'];version=observed['version']
        payload=bytes(int(row['b'+str(i)])for i in range(int(row['payload_len'])))
        io.require(payload.hex()==observed['data_hex'] and len(payload)==observed['bytes']
            and hashlib.sha256(payload).hexdigest().upper()==observed['sha256'] and int(row['slot'])==observed['active_slot'],
            'Every exported vector and slot must equal the actual resident observation')
        topology=bytes.fromhex(row['topology_hex']);context=dict(mapping.context(2 if version&0xffff==2 else version),recipe_version=version)
        recipe=decode(topology,payload,context);values={r['name']:r['raw']for r in recipe['payload']['fields']}
        samples=[dict(index=t['index'],clip=mapping.resource_name(values[f"task{t['index']}.sample.resource_index"],
                     2 if version&0xffff==2 else version),time_raw16=values[f"task{t['index']}.sample.normalized_time_raw16"])
                 for t in recipe['tasks']if t['type_id']==1]
        decoded.append(dict(label=label,slot=int(row['slot']),version=version,topology_hex=topology.hex(),payload_hex=payload.hex(),
            header=values['header'],tasks=recipe['tasks'],samples=samples,decoded_stream=recipe['payload'],
            topology_stream=recipe['topology'],context=context,resident_vector_exact=True))
    by_label={r['label']:r for r in decoded}
    for target in targets:
        a,b=target['before'],target['after'];needed=set(a['sampled_packet_labels']+b['sampled_packet_labels'])
        io.require(needed<=by_label.keys(),'Every sampled task endpoint required')
        if len(a['sampled_packet_labels'])==len(b['sampled_packet_labels'])==1:
            before,after=[by_label[r['sampled_packet_labels'][0]]for r in (a,b)]
            target['sampled_topology_changed']=before['topology_hex']!=after['topology_hex']
            target['sampled_slot_pair']=[before['slot'],after['slot']]
            target['sampled_headers']=[before['header'],after['header']]
        target['sampled_recipes']=[dict(label=label,samples=by_label[label]['samples'])for label in sorted(needed)]
    tools.check_unchanged()
    io.require(all(io.pin(r['path'])==r for r in (rr,pr,er,nr)) and pin_demo(candidate['path'])==candidate,'Task diagnostic parent changed')
    report=dict(schema='remaining-sampled-task-input-diagnostic.v1',producer=io.pin(__file__),comparison=rr,phase=pr,epochs=er,
        native=nr,candidate=candidate,pawn=pawn,pawn_wire_handle=handle,resource_map=mapping.reference,
        codec=io.pin(Path(decode.__code__.co_filename)),toolset=tools.receipt(),export_command=command,temporary_export=io.pin(export),
        rows=decoded,targets=targets,all32resident_vectors_exact=True,all32full_vectors_and_topologies_roundtrip=True,
        displayed_label_is_not_sampled_recipe_label=True,graph_generation_clock_qualified=False,
        root_cause_proved=False,thresholds_changed=False,candidate_changed=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),packet_rows=len(decoded),targets=[dict(pair=t['pair'],
        sampled_before=t['before']['sampled_packet_labels'],sampled_after=t['after']['sampled_packet_labels'],
        topology_changed=t.get('sampled_topology_changed'))for t in targets],temporary_export=report['temporary_export'])))


if __name__=='__main__':main()

"""Decode full recorded Aim fields without borrowing a native sampler clock.

This source-only diagnostic preserves every selected label and its predecessor.
Packet header versions choose the qualified current resource widths. Source
eye/body and serialized tasks may have different publication phases; their
differences are reported rather than asserted to be simultaneous bone inputs.
Temporary exports stay available until the saved numeric report is checked.
"""
import argparse
import csv
import json
import subprocess
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import resident_path
from .audit_native_recipe_epochs_v5 import HEADER_PATHS, header_value
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire
from .task_resource_index_map_v2 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .source_aim_values_v1 import source_angles
from .native_label_seam_screen_v1 import wrapped_step


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('source-axis','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    ar,axis=io.document(args.source_axis);mr,motion=io.document(axis['motion']['path'])
    cr,control=io.document(axis['closed_control']['path'])
    io.require(mr==axis['motion'] and cr==axis['closed_control']==motion['control']
        and control['recorded_demo']==motion['source'] and control['owned_process_closed']
        and control['process_exit_code']==0, 'Exact closed source pilot required')
    source=motion['source'];io.require(pin_demo(source['path'])==source,'Untouched recorded demo required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase serialized Aim diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    motion_rows={}
    for window in motion['windows']:
        for r in window['rows']:
            if r['tick'] in motion_rows:io.require(motion_rows[r['tick']]==r,'Conflicting source rows')
            motion_rows[r['tick']]=r
    windows=axis['windows'];labels=sorted({label for w in windows for label in range(w['start']-1,w['start']+32)})
    io.require(len(windows)==6 and len(labels)==198 and set(labels)<=motion_rows.keys(),
               'All six32-label windows and predecessors required')
    tools=Toolset();mapping=ResourceIndexMap.current()
    pawn=control['local_player']['pawn_index'];handle=control['local_player']['pawn_wire_handle'];serial=handle>>14
    data=Path(source['path']).read_bytes();cid=class_id(data,'CCSPlayerPawn')
    checkpoints={f[2]for f in wire.frames(data)if f[1]&~64==13}
    temporary=[];duplicates=[];commands=[]
    def fields(queries,kind):
        path=args.out.with_suffix('.'+kind+'-query.json')
        with path.open('x',encoding='utf8',newline='')as stream:json.dump(dict(queries=queries),stream)
        temporary.append(io.pin(path))
        command=[str(tools.tool('audit-entity-fields')),source['path'],str(path)];commands.append(command)
        raw=subprocess.check_output(command,timeout=180)
        io.require(len(raw)<16*1024**2,'Bounded complete source response required')
        rows,evidence=reconcile(json.loads(raw),checkpoints);duplicates.extend(evidence)
        return rows
    def query(label,paths):return dict(tick=label,entity_id=pawn,serial=serial,class_id=cid,field_paths=paths)
    seed=fields([query(labels[0],[])],'seed')
    version_path=resident_path(seed,'m_nSerializePoseRecipeVersionAG2')
    io.require(version_path==HEADER_PATHS['version'],'Exact current recipe version schema required')
    rows=fields([query(label,[version_path])for label in labels],'version');versions={}
    for r in rows:
        io.require(r['entity_id']==pawn and r['serial']==serial and r['class_id']==cid
            and r['tick']in labels and r['field_path']==version_path and r['tick']not in versions,
            'Unique exact source version identity required')
        versions[r['tick']]=header_value('version',r)
    io.require(set(versions)==set(labels),'Version for every selected packet required')
    raw_path=args.out.with_suffix('.temporary.csv')
    command=[str(tools.tool('demo-writer')),'pose',source['path'],'--entity',str(pawn),
             '--from',str(labels[0]),'--to',str(labels[-1]),'--output',str(raw_path)]
    io.require(not raw_path.exists(),'Fresh temporary pose export required');commands.append(command)
    subprocess.run(command,check=True,capture_output=True,timeout=180);temporary.append(io.pin(raw_path))
    with raw_path.open(newline='',encoding='utf8')as stream:
        exported={int(r['tick']):r for r in csv.DictReader(stream)if int(r['tick'])in versions}
    io.require(set(exported)==set(labels),'Export every selected recipe and predecessor')
    decoded_rows={}
    for label in labels:
        record=exported[label];version=versions[label]
        context=dict(mapping.context(2 if version&0xffff==2 else version),recipe_version=version)
        payload=bytes(int(record['b'+str(i)])for i in range(int(record['payload_len'])))
        topology=bytes.fromhex(record['topology_hex']);decoded=decode(topology,payload,context)
        io.require(encode_fields(decoded['payload'])==payload and encode_fields(decoded['topology'])==topology,
                   'Full-vector and topology round trip required')
        aims=[task for task in decoded['tasks']if task['type_id']==14]
        io.require(len(aims)==1,'Exactly one recorded Aim task required')
        prefix=f"task{aims[0]['index']}.aim."
        fields={f['name'][len(prefix):]:f['raw']for f in decoded['payload']['fields']if f['name'].startswith(prefix)}
        original=motion_rows[label];sm=original['source_motion'];expected=source_angles(sm['m_angEyeAngles'],sm['m_angRotation'])
        decoded_rows[label]=dict(label=label,server_tick=original['server_tick'],version=version,
            active_slot=int(record['slot']),topology_hex=record['topology_hex'],payload_bytes=len(payload),
            yaw=fields['member74.raw16']/65535*180-90,pitch=fields['member78.raw16']/65535*180-90,
            fields=fields,source_eye=sm['m_angEyeAngles'],source_body=sm['m_angRotation'],
            source_relative_angles=expected,source_and_recipe_publication_phase_equivalence_claimed=False)
    summaries=[]
    for window in windows:
        points=[]
        for label in range(window['start'],window['start']+32):
            original=motion_rows[label];before=decoded_rows[original['previous_packet_label']];after=decoded_rows[label]
            elapsed=after['server_tick']-before['server_tick']
            io.require(elapsed>0,'Positive actual recorded server clock span required')
            points.append(dict(label=label,yaw_rate=wrapped_step(before['yaw'],after['yaw'])/elapsed,
                pitch_rate=wrapped_step(before['pitch'],after['pitch'])/elapsed))
        summaries.append(dict(case=window['case'],repeat=window['repeat'],start=window['start'],
            serialized_fast_yaw_packet_pairs=sum(2.8<p['yaw_rate']<=5 for p in points),
            maximum_serialized_yaw_rate=max(p['yaw_rate']for p in points),points=points))
    tools.check_unchanged()
    io.require(pin_demo(source['path'])==source and io.pin(args.source_axis)==ar,'Source diagnostic inputs changed')
    result=dict(schema='recorded-pilot-serialized-aim-diagnostic.v1',producer=io.pin(__file__),source_axis=ar,
        motion=mr,closed_control=cr,source=source,resource_map=mapping.reference,
        codec=io.pin(Path(decode.__code__.co_filename)),toolset=tools.receipt(),commands=commands,
        source_versions=versions,selected_packet_rows=len(decoded_rows),windows=summaries,
        rows=list(decoded_rows.values()),identical_checkpoint_fields=duplicates,
        temporary_exports_pending_retirement=temporary,full_vector_roundtrips_pass=True,
        resident_native_wire_equivalence_qualified=False,bone_evaluation_time_qualified=False,
        source_counts_are_not_native_pair_counts=True,calibration_changed=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),packet_rows=len(decoded_rows),
        windows=[{k:v for k,v in w.items()if k!='points'}for w in summaries])))


if __name__=='__main__':main()

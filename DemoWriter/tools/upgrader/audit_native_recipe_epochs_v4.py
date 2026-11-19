"""Match coherent native resident recipe bytes to exact recorded packet states.

The lookup compares complete bytes, version and active slot, without fitting a
tick offset. It establishes resident network state only, never bone-evaluation
time, interpolation phase, source-pose accuracy or converter qualification.
"""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .checkpoint_field_observations_v1 import reconcile
from .partition_native_observation_v1 import verify as verify_projection
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import resident_path,packet_server_clock
from .external_cs2_upgrader_v1 import wire

RADIUS=8
HEADER_PATHS={'bytes':[9,33],'active_slot':[9,34],'version':[9,35]}
HEADER_NAMES={'bytes':'m_SerializePoseRecipeAG2Dynamic','active_slot':'m_nSerializePoseRecipeAG2ActiveSlot',
              'version':'m_nSerializePoseRecipeVersionAG2'}


def header_value(name,row):
    kind='I32'if name=='version'else'U32'
    field_name=row['field_name'];value=row['value']
    io.require(field_name=='<vector length>'if name=='bytes'else
        name=='active_wire_handle'or field_name.endswith('.'+HEADER_NAMES[name]),'Source recipe schema differs')
    io.require(value.startswith(kind+'(')and value.endswith(')'),'Exact typed source recipe header required')
    return int(value[len(kind)+1:-1])


def recipe_key(version,slot,data):
    io.require(type(version)is int and type(slot)is int and 0<=slot<1024 and type(data)is bytes and 4<=len(data)<=512,
               'Bounded exact resident recipe key required')
    return version,slot,data


def match_recipe(sample,states):
    meta=sample['graph_fields']['_observed_recipe_wire'];data=bytes.fromhex(meta['data_hex'])
    io.require(meta['schema']=='paired-resident-recipe-observation.2000947.v1'and meta['native_graph_member']is False and
        meta['full_recipe_and_pose_bracket_equal']and meta['bone_evaluation_epoch_qualified']is False and
        len(data)==meta['bytes']and hashlib.sha256(data).hexdigest().upper()==meta['sha256'],
        'Complete coherent recipe annotation required')
    key=recipe_key(meta['version'],meta['active_slot'],data)
    matched=sorted((r for r in states if recipe_key(r['version'],r['active_slot'],r['data'])==key),key=lambda r:r['tick'])
    handles=sorted({r['active_wire_handle']for r in matched});native=sample['active_weapon_wire_handle']
    valid=bool(matched)and handles==[native]
    classification=('no_exact_recipe_epoch'if not matched else'exact_recipe_ambiguous_held_epoch'if len(handles)>1 else
        'exact_recipe_native_held_disagrees'if not valid else'exact_recipe_single_packet'if len(matched)==1 else'exact_recipe_held_epoch')
    return dict(demo_label=sample['demo_label'],client_tick=sample['client_tick'],
        native_active_wire_handle=native,native_version=meta['version'],native_active_slot=meta['active_slot'],
        native_data_sha256=meta['sha256'],matched_packet_labels=[r['tick']for r in matched],
        matched_packet_server_ticks=[r['server_tick']for r in matched],matched_source_active_handles=handles,
        measured_label_differences=[r['tick']-sample['demo_label']for r in matched],
        classification=classification,resident_identity_binding_unambiguous=valid,
        bone_evaluation_epoch_qualified=False,offset_applied=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--observation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--label-range',type=int,nargs=2,metavar=('FIRST','LAST'));a=p.parse_args(argv)
    nr,native=document(a.observation);projection_ref=verify_projection(nr,native)
    io.require(native['state']=='observations_collected'and native['process_exit_code']==0 and not native['failures']and
        all(native[k]for k in('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed','fps_limit_controls_restored','adapter_sources_unchanged')),
        'Successful restored owned observation required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));source=native['demo']
    io.require(pin_demo(source['path'])==source,'Observed candidate/control demo changed')
    samples=[r for w in native['running_windows']for r in w['rows']]
    if a.label_range:
        first,last=a.label_range;io.require(2<=first<=last,'Bounded ordered label interval required')
        samples=[r for r in samples if first<=r['demo_label']<=last]
    io.require(samples and all('_observed_recipe_wire'in r['graph_fields']for r in samples),'Recipe-bearing native running rows required')
    actors={(r['pawn'],r['pawn_wire_handle'])for r in samples};io.require(len(actors)==1,'One exact observed actor generation required')
    pawn,handle=next(iter(actors));serial=handle>>14
    data=Path(source['path']).read_bytes();cid=class_id(data,'CCSPlayerPawn')
    packets=sorted({f[2]for f in wire.frames(data)if f[1]&~64 in(7,13)and f[2]>=2})
    requested={t for row in samples for t in range(max(2,row['demo_label']-RADIUS),row['demo_label']+RADIUS+1)}
    labels=[t for t in packets if t in requested];io.require(1<=len(labels)<=2048,'Bounded source recipe windows required')
    clock=packet_server_clock(data,labels);by_label={label:tick for tick,label in clock.items()}
    io.require(len(by_label)==len(labels)==len(clock),'One explicit server tick for every indexed packet required')
    checkpoint_labels={f[2]for f in wire.frames(data)if f[1]&~64==13};duplicates=[]
    tools=Toolset()
    def fields(queries,kind):
        path=a.out.with_suffix('.'+kind+'-query.json');created=False
        try:
            with path.open('x',encoding='utf8',newline='')as f:
                created=True;json.dump(dict(queries=queries),f)
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(path)],timeout=180)
            io.require(len(raw)<16*1024**2,'Bounded exact source response required');
            rows,evidence=reconcile(json.loads(raw),checkpoint_labels)
            duplicates.extend(dict(phase=kind,**entry)for entry in evidence)
            return rows
        finally:
            if created and path.exists():
                io.ordinary_path(path,(io.SCRATCH,))
                subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:RECIPE_EPOCH_QUERY -ErrorAction Stop'],
                    env={**os.environ,'RECIPE_EPOCH_QUERY':str(path)},check=True,capture_output=True)
    def query(t,paths):return dict(tick=t,entity_id=pawn,serial=serial,class_id=cid,field_paths=paths)
    def u32(value):
        io.require(value.startswith('U32(')and value.endswith(')'),'Typed source U32 required');return int(value[4:-1])
    seed=fields([query(labels[0],[])],'seed');active_path=resident_path(seed,'m_hActiveWeapon')
    headers=fields([query(t,[*HEADER_PATHS.values(),active_path])for t in labels],'headers');values=collections.defaultdict(dict)
    expected={tuple(v):k for k,v in HEADER_PATHS.items()};expected[tuple(active_path)]='active_wire_handle'
    for r in headers:
        io.require(r['entity_id']==pawn and r['serial']==serial and r['tick']in by_label and tuple(r['field_path'])in expected,
                   'Unexpected source recipe header identity/path')
        name=expected[tuple(r['field_path'])]
        io.require(name not in values[r['tick']],'Duplicate source header')
        values[r['tick']][name]=header_value(name,r)
    io.require(set(values)==set(labels)and all(set(v)==set(expected.values())and 4<=v['bytes']<=512 for v in values.values()),
               'Complete bounded source recipe headers required')
    payloads=collections.defaultdict(dict)
    for start in range(0,len(labels),32):
        chunk=labels[start:start+32]
        result=fields([query(t,[[*HEADER_PATHS['bytes'],i]for i in range(values[t]['bytes'])])for t in chunk],f'bytes-{start}')
        for r in result:
            path=r['field_path'];tick=r['tick']
            io.require(r['entity_id']==pawn and r['serial']==serial and tick in chunk and len(path)==3 and
                path[:2]==HEADER_PATHS['bytes']and 0<=path[2]<values[tick]['bytes']and path[2]not in payloads[tick],
                'Unexpected or duplicate source recipe byte')
            value=u32(r['value']);io.require(0<=value<=255,'Exact source byte required');payloads[tick][path[2]]=value
    states=[]
    for t in labels:
        header=values[t];io.require(set(payloads[t])==set(range(header['bytes'])),'Complete source vector required')
        states.append(dict(tick=t,server_tick=by_label[t],**header,data=bytes(payloads[t][i]for i in range(header['bytes']))))
    rows=[match_recipe(r,states)for r in samples]
    tools.check_unchanged();io.require(io.pin(a.observation)==nr and pin_demo(source['path'])==source,'Epoch inputs changed')
    result=dict(schema='native-resident-recipe-epoch-audit.v2',producer=io.pin(__file__),observation=nr,observation_partition=projection_ref,source=source,
        checkpoint_reconciler=io.pin(Path(__file__).with_name('checkpoint_field_observations_v1.py')),
        identical_checkpoint_fields=duplicates,tools=tools.receipt(),source_pawn=pawn,source_wire_handle=handle,index_radius_packet_labels=RADIUS,
        indexed_packet_count=len(states),indexed_packet_labels=labels,accepted_frames=len(rows),rows=rows,
        classifications=dict(collections.Counter(r['classification']for r in rows)),
        unambiguous_resident_identity_frames=sum(r['resident_identity_binding_unambiguous']for r in rows),
        selection_label_range=a.label_range,offset_fitted=False,all_recipe_bytes_compared=True,
        bone_evaluation_epoch_qualified=False,source_pose_accuracy_qualified=False,conversion_qualified=False,promoted=False,
        limitations='Exact resident bytes/version/slot identify recorded network epochs in an explicit bounded packet neighborhood. Held recipes can span multiple packets;ambiguous held identities remain ambiguous. Coherent cached bones do not establish their evaluation epoch or interpolation sample.')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),accepted_frames=len(rows),classifications=result['classifications'],
        unambiguous_resident_identity_frames=result['unambiguous_resident_identity_frames'])))
    return 0


if __name__=='__main__':raise SystemExit(main())

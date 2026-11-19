"""Cold-check source-origin sampling on complete retained native histories.

Missing source packets are read from the untouched original DEM using the
existing exact-lifetime typed reader. Native snapshot/cache/physical origins
are checks only; all mismatches remain explicit. No motion group is changed.
"""
import argparse
import collections
import json
from pathlib import Path
import struct
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .component_seam_dataset_v10 import load_audit
from .current_toolset_v1 import Toolset
from .audit_running_pose_components_v10 import motion_value
from .audit_external_player_state_v1 import class_id
from .external_cs2_upgrader_v1 import wire
from .checkpoint_field_observations_v1 import reconcile
from .demo_file_io_v1 import pin_demo
from .source_scene_origin_v1 import FIELDS,origin,sample,qualify_linear_channel


def catalog(audit,native,prefix,tools):
    source=audit['source'];io.require(pin_demo(source['path'])==source,'Untouched original source required')
    facts={};provenance={}
    for row in audit['rows']:
        label=row['source_body_snapshot_label'];fields={k:row['source_motion'][k]for k in FIELDS}
        io.require(label not in facts or facts[label]['fields']==fields,'Unique source origin fields required')
        facts[label]=dict(fields=fields,position=origin(fields),origin_input='retained_exact_source_motion_audit')
    needed=sorted({label for row in audit['source_phase_rows']for label in row['source_scene_sample']['original_source_labels']})
    missing=sorted(set(needed)-facts.keys());temporary=[];commands=[];duplicates=[]
    actors={(r['pawn'],r['pawn_wire_handle'])for r in audit['rows']};io.require(len(actors)==1,'Exact one-pawn source motion required')
    pawn,handle=next(iter(actors));data=Path(source['path']).read_bytes();cid=class_id(data,'CCSPlayerPawn')
    if missing:
        paths={name:audit['source_motion_field_paths'][name]for name in FIELDS};by_path={tuple(v):k for k,v in paths.items()}
        query=Path(str(prefix)+'.origin-query.json');io.require(not query.exists(),'Fresh exact-source query required')
        queries=[dict(tick=t,entity_id=pawn,serial=handle>>14,class_id=cid,field_paths=list(paths.values()))for t in missing]
        with query.open('x',encoding='utf8',newline='')as f:json.dump(dict(queries=queries),f)
        temporary.append(io.pin(query));command=[str(tools.tool('audit-entity-fields')),source['path'],str(query)];commands.append(command)
        raw=subprocess.check_output(command,timeout=180);io.require(len(raw)<16*1024**2,'Bounded missing-origin response required')
        checkpoints={f[2]for f in wire.frames(data)if f[1]&~64==13};rows,duplicates=reconcile(json.loads(raw),checkpoints)
        values=collections.defaultdict(dict)
        for row in rows:
            name=by_path.get(tuple(row['field_path']))
            io.require(row['tick']in missing and row['entity_id']==pawn and row['serial']==handle>>14 and row['class_id']==cid
                and name is not None and name not in values[row['tick']]and 'CBodyComponent'in row['field_name'],
                'Exact original pawn generation and origin-component schema required')
            values[row['tick']][name]=motion_value(name,row['value'])
        io.require(set(values)==set(missing)and all(set(v)==set(FIELDS)for v in values.values()),'All missing original source components required')
        for label,fields in values.items():facts[label]=dict(fields=fields,position=origin(fields),origin_input='direct_original_typed_read')
    io.require(set(needed)<=facts.keys(),'Every independently sampled source endpoint required')
    return {str(label):facts[label]for label in needed},dict(source=source,pawn=pawn,pawn_wire_handle=handle,
        class_id=cid,directly_read_labels=missing,commands=commands,temporary_queries=temporary,identical_checkpoint_fields=duplicates)


def checked_rows(audit,native,values):
    rows=[];counts=collections.Counter();refusals=[]
    io.require(len(audit['rows'])==len(audit['source_phase_rows']),'Complete motion/phase rows required')
    for raw,phase in zip(audit['rows'],audit['source_phase_rows'],strict=True):
        io.require((raw['demo_label'],raw['client_frame'])==(phase['label'],phase['client_frame']),'Exact native/phase pairing required')
        prediction=sample(phase,values);h=raw['graph_fields']['_observed_body_pose_history'];scene=h['scene_transform_history']
        context_mode=1 if prediction['branch']=='secondary_newest_reset'else phase['scene_sampler']['mode']
        context,=[c for c in scene['histories']if c['mode']==context_mode]
        source_checks=[]
        for tick,label in zip(prediction['source_ticks'],prediction['source_labels'],strict=True):
            point,=[p for p in context['entries']if p['tick']==tick];blob=bytes.fromhex(point['value_hex'])
            io.require(len(blob)==96 and blob[0x54]==0 and struct.unpack_from('<I',blob,0x48)[0]==0xffffffff,
                       'Bound unparented continuous source transform required')
            expected=struct.pack('<3f',*values[str(label)]['position']).hex();exact=expected==blob[:12].hex()
            counts['snapshot_checks']+=1;counts['snapshot_exact']+=exact
            source_checks.append(dict(label=label,tick=tick,source_hex=expected,native_hex=blob[:12].hex(),bit_exact=exact))
        cache_applicable=phase['scene_sampler']['interpolator_cache_should_match']
        cache=bytes.fromhex(scene['output_hex'])[:12].hex();cache_equal=prediction['position_hex']==cache
        counts['cache_checks']+=cache_applicable;counts['cache_exact']+=cache_applicable and cache_equal
        local_root=struct.unpack_from('<3f',bytes.fromhex(h['working']['transforms_hex']))
        io.require(local_root==(0.,0.,0.),'Physical root verification requires an untranslated model root')
        physical=struct.pack('<3f',*raw['pawn_root']).hex();physical_equal=physical==prediction['position_hex']
        counts['physical_root_checks']+=1;counts['physical_root_exact']+=physical_equal;counts[prediction['branch']]+=1
        if not all(c['bit_exact']for c in source_checks)or(cache_applicable and not cache_equal)or not physical_equal:
            refusals.append(dict(label=raw['demo_label'],client_frame=raw['client_frame'],source_snapshots=source_checks,
                prediction=prediction,cache_applicable=cache_applicable,cache_hex=cache,physical_hex=physical))
        rows.append(dict(label=phase['label'],client_frame=phase['client_frame'],observed_time=phase['observed_time'],
            **prediction,source_snapshot_checks=source_checks,cache_check_applicable=cache_applicable,
            cache_bit_exact=cache_equal if cache_applicable else None,physical_root_bit_exact=physical_equal))
    return rows,dict(counts),refusals


def audit_loaded(audit_ref,audit,native,phase_ref,prefix,tools,channel):
    io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase source origin audit required')
    path=Path(str(prefix)+'.json');io.require(not path.exists(),'Fresh source origin report required');io.ordinary_path(path.parent,(io.SCRATCH,))
    values,proof=catalog(audit,native,prefix,tools);rows,counts,refusals=checked_rows(audit,native,values)
    tools.check_unchanged();io.require(pin_demo(audit['source']['path'])==audit['source'],'Original source changed')
    result=dict(schema='source-sampled-scene-origin-audit.v1',producer=io.pin(__file__),sampler_producer=io.pin(Path(__file__).with_name('source_scene_origin_v1.py')),
        motion=audit_ref,phase=phase_ref,observation=audit['observation'],source=audit['source'],candidate=audit['candidate'],
        channel=channel,catalog=values,catalog_proof=proof,tools=tools.receipt(),rows=rows,counts=counts,refusals=refusals,
        all_rows_retained=True,source_origin_channel_qualified=not refusals,native_positions_used_as_input=False,
        interpolation_cache_and_applied_physical_root_checked=True,groups_or_thresholds_changed=False,
        graph_generation_clock_qualified=False,conversion_qualified=False,promoted=False)
    with path.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    return io.pin(path),result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('motion','phase','out-prefix'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);ar,audit,native=load_audit(args.motion,args.phase);pr=io.pin(args.phase)
    report,result=audit_loaded(ar,audit,native,pr,args.out_prefix,Toolset(),qualify_linear_channel())
    print(json.dumps(dict(report=report,counts=result['counts'],refusals=len(result['refusals']),qualified=result['source_origin_channel_qualified'])))
    return 0 if result['source_origin_channel_qualified']else 1


if __name__=='__main__':raise SystemExit(main())

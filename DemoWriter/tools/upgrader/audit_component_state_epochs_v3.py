"""Test a raw entity simulation-time interpretation against recorded held state.

Uses the DEM's declared server interval, never an offset or best-match search.
This diagnostic does not qualify a bone timestamp or admit production joins.
"""
import argparse
import collections
import json
import math
import os
from pathlib import Path
import struct
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .current_toolset_v1 import Toolset
from .checkpoint_field_observations_v1 import reconcile
from .partition_native_observation_v1 import verify as verify_projection
from .demo_file_io_v1 import pin_demo
from .audit_running_pose_v1 import resident_path,packet_server_clock
from .audit_external_player_state_v1 import class_id
from .external_cs2_upgrader_v1 import wire,payload,one_field


def declared_interval(data):
    values=[]
    for f in wire.frames(data):
        kind=f[1]&~64
        if kind not in(7,8,13):continue
        body=one_field(payload(f),2)if kind==13 else payload(f)
        for message in wire.messages(one_field(body,3)):
            if message[0]!=40:continue
            hits=[v for n,w,v,_ in wire.fields(message[1])if n==13 and w==5]
            io.require(len(hits)==1,'Explicit server interval in every ServerInfo required')
            value=struct.unpack('<f',hits[0])[0]
            io.require(math.isfinite(value)and 1/256<=value<=1/10,'Bounded positive declared server interval required')
            values.append(dict(frame_offset=f[0],frame_label=f[2],raw_hex=hits[0].hex(),seconds=value))
    io.require(values and len({r['seconds']for r in values})==1,'One unchanged recorded server interval required')
    return values[0]['seconds'],values


def tick_candidate(field,interval):
    decl=field['declaration'];raw=bytes.fromhex(field['raw_hex'])
    io.require(decl['schema_class']=='C_BaseEntity'and decl['field']=='m_flSimulationTime'and
        decl['offset']==0x3b8 and decl['read_width_bytes']==4 and len(raw)==4,
        'Exact current schema-bound simulation-time bytes required')
    seconds=struct.unpack('<f',raw)[0]
    io.require(math.isfinite(seconds)and 0<=seconds/interval<1<<31,'Finite bounded simulation-time interpretation required')
    value=seconds/interval;tick=round(value)
    io.require(abs(value-tick)<=.0625,'Simulation-time interpretation must be within1/16recorded tick')
    return tick


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--observation',type=Path,required=True);p.add_argument('--recipe-epochs',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    nr,native=document(a.observation);projection_ref=verify_projection(nr,native);er,epochs=document(a.recipe_epochs)
    io.require(native['state']=='observations_collected'and native['process_exit_code']==0 and
        all(native[k]for k in('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed','fps_limit_controls_restored','adapter_sources_unchanged')),
        'Successful closed current observation required')
    io.require(epochs['schema']=='native-resident-recipe-epoch-audit.v2'and epochs['observation']==nr,
               'Exact same-observation recipe lookup required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));source=native['demo'];io.require(pin_demo(source['path'])==source,'Recorded DEM changed')
    data=Path(source['path']).read_bytes();interval,interval_sources=declared_interval(data)
    rows=[r for w in native['running_windows']for r in w['rows']]
    io.require(len(rows)==len(epochs['rows']),'Complete unfiltered recipe/component observation coverage required')
    actors={(r['pawn'],r['pawn_wire_handle'])for r in rows};io.require(len(actors)==1,'One exact actor generation required')
    pawn,handle=next(iter(actors));cid=class_id(data,'CCSPlayerPawn');pending=[]
    for row,epoch in zip(rows,epochs['rows']):
        info=row['graph_fields']['_component_epoch_candidates'];io.require(info['full_outer_bracket_equal']and
            row['demo_label']==epoch['demo_label']and row['client_tick']==epoch['client_tick']and
            len(epoch['matched_packet_labels'])==1,'Exact paired component/recipe row required')
        pawn_tick=tick_candidate(info['fields']['pawn']['m_flSimulationTime'],interval)
        weapon_tick=tick_candidate(info['fields']['weapon']['m_flSimulationTime'],interval)
        pending.append((row,epoch,pawn_tick,weapon_tick))
    packets=sorted({f[2]for f in wire.frames(data)if f[1]&~64 in(7,13)and f[2]>=2})
    clock=packet_server_clock(data,packets)
    wanted={tick for _,_,pt,wt in pending for tick in(pt,wt)}
    io.require(wanted<=set(clock),'Every component candidate tick must name an explicit recorded packet')
    labels=sorted({clock[t]for t in wanted});tools=Toolset()
    checkpoint_labels={f[2]for f in wire.frames(data)if f[1]&~64==13};duplicates=[]
    def read_fields(queries,phase):
        path=a.out.with_suffix('.'+phase+'-query.json');created=False
        try:
            with path.open('x',encoding='utf8',newline='')as f:created=True;json.dump(dict(queries=queries),f)
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(path)],timeout=180)
            io.require(len(raw)<16*1024**2,'Bounded component source lookup required');
            rows,evidence=reconcile(json.loads(raw),checkpoint_labels)
            duplicates.extend(dict(phase=phase,**entry)for entry in evidence)
            return rows
        finally:
            if created and path.exists():
                io.ordinary_path(path,(io.SCRATCH,))
                subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:COMPONENT_STATE_QUERY -ErrorAction Stop'],
                    env={**os.environ,'COMPONENT_STATE_QUERY':str(path)},check=True,capture_output=True)
    def query(t,paths):return dict(tick=t,entity_id=pawn,serial=handle>>14,class_id=cid,field_paths=paths)
    seed=read_fields([query(labels[0],[])],'seed');path=resident_path(seed,'m_hActiveWeapon')
    raw=read_fields([query(t,[path])for t in labels],'held');active={}
    for r in raw:
        io.require(r['entity_id']==pawn and r['serial']==handle>>14 and r['field_path']==path and r['tick']not in active and
            r['value'].startswith('U32(')and r['value'].endswith(')'),'Exact-generation source held identity required')
        active[r['tick']]=int(r['value'][4:-1])
    io.require(set(active)==set(labels),'Complete source component lookup required');result_rows=[]
    for row,epoch,pt,wt in pending:
        target=active[clock[pt]];observed=row['active_weapon_wire_handle']
        result_rows.append(dict(demo_label=row['demo_label'],recipe_packet_label=epoch['matched_packet_labels'][0],
            recipe_packet_server_tick=epoch['matched_packet_server_ticks'][0],pawn_simulation_tick_candidate=pt,
            weapon_simulation_tick_candidate=wt,pawn_and_weapon_simulation_candidates_equal=pt==wt,
            entity_packet_label_candidate=clock[pt],source_active_wire_handle=target,native_active_wire_handle=observed,
            source_component_identity_matches=target==observed,offset_fitted=False,
            previous_animation_update_tick_candidate=row['graph_fields']['_component_epoch_candidates']['fields']['pawn']['m_nPrevAnimUpdateTick']['i32_candidate']))
    tools.check_unchanged();io.require(all(io.pin(r['path'])==r for r in(nr,er))and pin_demo(source['path'])==source,'Component inputs changed')
    result=dict(schema='component-state-epoch-diagnostic.v2',producer=io.pin(__file__),observation=nr,observation_partition=projection_ref,recipe_epochs=er,
        source=source,tools=tools.receipt(),
        checkpoint_reconciler=io.pin(Path(__file__).with_name('checkpoint_field_observations_v1.py')),
        identical_checkpoint_fields=duplicates,declared_server_interval=interval,server_interval_sources=interval_sources,
        accepted_frames=len(result_rows),matching_frames=sum(r['source_component_identity_matches']for r in result_rows),
        mismatching_frames=sum(not r['source_component_identity_matches']for r in result_rows),
        rows=result_rows,offset_fitted=False,production_join_qualified=False,bone_evaluation_epoch_qualified=False,
        native_float_type_interpretation_qualified=False,conversion_qualified=False,promoted=False,
        limitations='Empirical test of raw schema-bound simulation-time float32 candidates using the recorded server interval. Exact packet lookups and held-state checks do not qualify a bone timestamp,interpolation fraction,all-action clock or production source join.')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),frames=result['accepted_frames'],matches=result['matching_frames'],mismatches=result['mismatching_frames'],interval=interval)))
    return 0


if __name__=='__main__':raise SystemExit(main())

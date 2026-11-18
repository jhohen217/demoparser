"""Audit uninterrupted native death/respawn metadata against original signals."""
import argparse
import bisect
import collections
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .timing_signal_deltas_v1 import expand_signals
from .audit_external_player_state_v1 import class_id
from .external_cs2_upgrader_v1 import wire as demo_wire


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('plan','native','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);pr,plan=io.document(a.plan);nr,native=document(a.native)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    io.require(native['schema'] in {'owned-readonly-body-lifecycle.'+v+'.v1' for v in ('2000943','2000945')}and native['state']=='observations_collected'and
        not native['failures']and native['process_exit_code']==0 and not native['owned_shutdown']['forced_termination']and
        all(native.get(k)is True for k in ('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed',
            'body_lifecycle_source_unchanged','fps_limit_controls_restored','fps_limit_source_unchanged','shutdown_control_source_unchanged')),
        'Closed unchanged and restored native lifecycle run required')
    io.require(pin_demo(native['demo']['path'])==native['demo']==plan['source_candidate'],'Exact lifecycle candidate required')
    for key in ('producer','reader','body_lifecycle_source','fps_limit_control_source','shutdown_control_source'):
        io.require(io.pin(native[key]['path'])==native[key],'Native lifecycle producer/helper changed')
    io.require(len(native['samples'])==1 and len(native['running_windows'])==1,'One uninterrupted native window required')
    sample=native['samples'][0];window=native['running_windows'][0]
    io.require(sample['requested_tick']==sample['actual_paused_console_label']==plan['paused_tick']and
        sample['console_label_stable']and len(sample['body_lifecycle'])==1 and not sample['actors']and
        window['paused_start_label']==plan['paused_tick']and window['timescale']==plan['timescale']and
        window['wall_seconds']==plan['running_seconds']and window['sample_limit']==plan['sample_limit']and
        native['fps_limit']==plan['fps_limit']and window['paused_end_clock_matches_console'],
        'Complete predeclared lifecycle window and console labels required')
    rows=window['rows'];ticks=[r['demo_label']for r in rows]
    io.require(ticks==sorted(set(ticks))and ticks and ticks[0]>=plan['paused_tick'],'Unique forward native labels required')
    sr,signals=io.document(plan['original_signals']['path']);io.require(sr==plan['original_signals'],'Original signals changed')
    actor=plan['actor'];io.require(signals['actor']==actor,'Original source actor differs')
    expected={r['tick']:r for r in expand_signals(signals['changes'],sorted(set(ticks)|{r['tick']for r in signals['changes']}))if r['tick']in set(ticks)}
    tools=Toolset();query=a.out.with_suffix('.query.json');pawn=actor['pawn'];wire=actor['pawn_wire']
    candidate_bytes=Path(native['demo']['path']).read_bytes();cid=class_id(candidate_bytes,'CCSPlayerPawn')
    published=sorted({f[2]for f in demo_wire.frames(candidate_bytes)if f[1]&~64 in (7,13)})
    io.require(published and published[0]<=ticks[0],'Source packet seed required')
    source_labels={t:published[bisect.bisect_right(published,t)-1]for t in ticks}
    query.write_text(json.dumps(dict(queries=[dict(tick=t,entity_id=pawn,class_id=cid,serial=wire>>14,
        field_paths=[[9,35],[9,33]])for t in sorted(set(source_labels.values()))])),encoding='utf8')
    blob=subprocess.check_output([str(tools.tool('audit-entity-fields')),native['demo']['path'],str(query)],timeout=120)
    io.require(len(blob)<4*1024**2,'Bounded lifecycle resident evidence required');resident=collections.defaultdict(dict)
    for row in json.loads(blob):resident[row['tick']][tuple(row['field_path'])]=row['value']
    failures=[];phases=collections.defaultdict(list);dead_first,dead_last=plan['expected_dead_interval']
    for row in rows:
        t=row['demo_label'];io.require(len(row['actors'])==1,'One bound lifecycle actor required');x=row['actors'][0];e=expected[t]['pawn']
        phase='before'if t<dead_first else'dead'if t<=dead_last else'after';phases[phase].append((t,x))
        checks=dict(generation=x['source_generation_present']and x['source_wire_handle']==wire and x['two_pass_equal'],
            health=x.get('health')==e['m_iHealth'],life_state=x.get('life_state')==e['m_lifeState'],
            resident_version=resident[source_labels[t]].get((9,35))==f"I32({x.get('recipe_version')})",
            resident_dynamic_length=resident[source_labels[t]].get((9,33))==f"U32({x.get('dynamic_bytes')})",
            live_graph=e['m_lifeState']!=0 or bool(x.get('graph_instance')and x.get('task_system')and x.get('pose_pool')))
        for ref in x['profiles']:io.require(io.pin(ref['path'])==ref,'Lifecycle layout profile changed')
        failures.extend(dict(tick=t,check=k)for k,v in checks.items()if not v)
    io.require(all(phases[k]for k in ('before','dead','after')),'Death and respawn must both be observed')
    minima=dict(before=plan['minimum_living_rows_each_side'],dead=plan['minimum_accepted_dead_rows'],after=plan['minimum_living_rows_each_side'])
    coverage={k:len(phases[k])>=v for k,v in minima.items()}
    edge_distance=dict(last_alive_to_death=dead_first-phases['before'][-1][0],first_dead_from_death=phases['dead'][0][0]-dead_first,
        last_dead_to_spawn=dead_last+1-phases['dead'][-1][0],first_alive_from_spawn=phases['after'][0][0]-(dead_last+1))
    coverage['boundary_neighbors']=all(0<=v<=plan['death_and_respawn_neighbor_max_label_distance']for v in edge_distance.values())
    failures.extend(dict(check='coverage.'+k)for k,v in coverage.items()if not v)
    summaries={}
    for k,values in phases.items():
        summaries[k]=dict(rows=len(values),first=values[0][0],last=values[-1][0],
            native_versions=dict(collections.Counter(x.get('recipe_version')for _,x in values)),
            graph_instances=sorted({x.get('graph_instance',0)for _,x in values}),
            task_systems=sorted({x.get('task_system',0)for _,x in values}),
            pose_pools=sorted({x.get('pose_pool',0)for _,x in values}),
            serialization_validity_counts=dict(collections.Counter(x.get('context_validity_count')for _,x in values)),
            cache_ids=sorted({g['cache_id']for _,x in values for g in x.get('cache_groups',[])}))
    edge_rows=[r for r in rows if abs(r['demo_label']-dead_first)<=4 or abs(r['demo_label']-(dead_last+1))<=4]
    tools.check_unchanged();qr=io.pin(query);io.ordinary_path(query,(io.SCRATCH,))
    subprocess.run(['powershell.exe','-NoProfile','-Command',
        "$ErrorActionPreference='Stop'; $p=$env:LIFECYCLE_QUERY; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop"],
        env={**os.environ,'LIFECYCLE_QUERY':str(query)},check=True,capture_output=True)
    result=dict(schema='native-source-body-lifecycle-audit.v1',producer=io.pin(__file__),plan=pr,native=nr,original_signals=sr,
        accepted_rows=len(rows),phases=summaries,boundary_distances=edge_distance,coverage=coverage,edge_rows=edge_rows,
        failures=failures,passed=not failures,retired_query=qr,refusals=window['refusals'],
        observed_graph_address_constant=len({x.get('graph_instance',0)for _,x in sum(phases.values(),[])})==1,
        held_packet_label_mappings=[dict(native_label=t,resident_packet_label=s)for t,s in source_labels.items()if t!=s],
        limitations='Uninterrupted converted-demo metadata only. Pointer equality cannot exclude destruction/reuse between observations, and does not prove Aim state-reset policy. Serialization validity, pose-cache storage and graph object lifetime are separate. No original pose accuracy, genuine-game death/rebirth semantics or full converter qualification.',
        conversion_qualified=False,promoted=False)
    a.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(json.dumps({k:result[k]for k in ('accepted_rows','phases','coverage','boundary_distances','failures','passed','observed_graph_address_constant')}))
    return 1 if failures else 0


if __name__=='__main__':raise SystemExit(main())

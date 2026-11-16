"""Extract eventless reload starts over exact old-demo weapon hold lifetimes.

Only original reload flags are scanned. Derived starts are independently bound
to live pawn ownership; checkpoint restores do not restart an existing hold.
Raw field output remains in memory and the generated dense query is retired.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import path_map,scalar,values_by_point
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_reload_intents_v1 import recorded_reload_observations


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--intents',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    args=p.parse_args(argv);fresh_directory(args.out)
    intent_ref,source=io.document(args.intents)
    io.require(source['schema']=='legacy-source-action-intents.v1'
               and pin_demo(source['source']['path'])==source['source'],
               'Unchanged independently extracted original required')
    args.out.mkdir();tools=Toolset();classes,packets=class_and_packet_index(source['source']['path'])
    packets=sorted(set(packets)|{t for t in source['checkpoints'] if t>0})
    holds=[h for h in source['hold_intervals'] if h['weapon_generation']]
    def request(tick,entity,serial,cls,paths):
        return dict(tick=tick,entity_id=entity,serial=serial,class_id=cls,field_paths=paths)
    def audit(queries,name):
        query=args.out/(name+'.json');query.write_text(json.dumps(dict(queries=queries)))
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['source']['path'],str(query)],timeout=180)
        io.require(len(raw)<=32*1024**2,'Bounded original reload field export required')
        return query,json.loads(raw)
    discovery={}
    for h in holds:
        g=h['weapon_generation'];discovery.setdefault(g['class_id'],
            request(h['start'],g['entity'],g['serial'],g['class_id'],[]))
    _,rows=audit(list(discovery.values()),'discovery-query')
    paths={cls:path_map([r for r in rows if r['class_id']==cls],
        ('m_bInReload','m_hOwnerEntity','m_hParent')) for cls in discovery}
    selected=[h for h in holds if 'm_bInReload' in paths[h['weapon_generation']['class_id']]]
    queries={};samples_by_hold=[]
    for h in selected:
        g=h['weapon_generation'];ticks=[t for t in packets if h['start']<=t<=h['end']]
        io.require(ticks and ticks[0]==h['start'],'Observed source hold opening required')
        samples_by_hold.append((h,ticks))
        for tick in ticks:
            key=(tick,g['entity'],g['serial'],g['class_id'])
            queries[key]=request(*key,paths=[paths[g['class_id']]['m_bInReload']])
    dense_query,rows=audit(list(queries.values()),'dense-reload-query')
    dense_query_ref=io.pin(dense_query)
    states={}
    for row in rows:
        state=scalar(row['value']);io.require(type(state) is bool,'Original reload field is not a resident Boolean')
        states[row['tick'],row['entity_id'],row['serial'],row['class_id']]=state
    edges=[];opening_true=[];gaps=[]
    for hold,ticks in samples_by_hold:
        g=hold['weapon_generation'];samples=[dict(tick=t,source=dict(
            m_bInReload=states[t,g['entity'],g['serial'],g['class_id']])) for t in ticks]
        if samples[0]['source']['m_bInReload']:opening_true.append(hold)
        observations=recorded_reload_observations(samples)
        edges.extend(dict(edge,pawn=hold['pawn'],pawn_wire=hold['pawn_wire'],
            weapon_handle=hold['handle'],weapon_generation=g) for edge in observations['starts'])
        gaps.extend(dict(gap,pawn=hold['pawn'],pawn_wire=hold['pawn_wire'],
            weapon_handle=hold['handle']) for gap in observations['snapshot_gaps'])
    guard_queries=[]
    pawn_paths={k:source['source_field_paths']['pawn'][k] for k in ('m_hActiveWeapon','m_iHealth','m_lifeState')}
    for edge in edges:
        g=edge['weapon_generation'];tick=edge['tick']
        guard_queries.extend([request(tick,edge['pawn'],edge['pawn_wire']>>14,
            classes['CCSPlayerPawn'],list(pawn_paths.values())),
            request(tick,g['entity'],g['serial'],g['class_id'],list(paths[g['class_id']].values()))])
    guard_rows=audit(guard_queries,'edge-guard-query')[1] if edges else []
    pawn_states=values_by_point([r for r in guard_rows if r['class_id']==classes['CCSPlayerPawn']],pawn_paths)
    weapon_states={}
    for cls,mapping in paths.items():
        weapon_states.update(values_by_point([r for r in guard_rows if r['class_id']==cls],mapping))
    for edge in edges:
        g=edge['weapon_generation'];tick=edge['tick']
        pawn=pawn_states[tick,edge['pawn'],edge['pawn_wire']>>14]
        weapon=weapon_states[tick,g['entity'],g['serial']]
        io.require(pawn['m_hActiveWeapon']==edge['weapon_handle'] and pawn['m_iHealth']>0
                   and pawn['m_lifeState']==0 and edge['pawn_wire'] in
                   (weapon.get('m_hOwnerEntity'),weapon.get('m_hParent')),
                   'Reload start lacks an exact active live pawn/weapon ownership witness')
        matches=[a for a in source['actions'] if a['kind']=='weapon_reload'
                 and a['tick']==tick and a['pawn_wire']==edge['pawn_wire']
                 and a['weapon']['handle']==edge['weapon_handle']]
        io.require(len(matches)<=1,'Ambiguous original reload event')
        edge.update(event_present=bool(matches),ownership_verified=True,source_fields=weapon,pawn_state=pawn)
    tools.check_unchanged();io.require(pin_demo(source['source']['path'])==source['source'],'Original changed')
    report=dict(schema='legacy-source-reload-edges.v1',producer=io.pin(__file__),intents=intent_ref,
        source=source['source'],toolset=tools.receipt(),reload_edges=edges,
        eventless_reload_edges=[e for e in edges if not e['event_present']],
        holds_scanned=len(selected),resident_flag_snapshots=len(states),
        source_packet_gaps=gaps,
        already_reloading_hold_starts=opening_true,
        original_reload_event_count=sum(a['kind']=='weapon_reload' for a in source['actions']),
        original_event_without_exact_flag_edge=[a for a in source['actions'] if a['kind']=='weapon_reload'
            and not any(a['tick']==e['tick'] and a['pawn_wire']==e['pawn_wire']
                        and a['weapon']['handle']==e['weapon_handle'] for e in edges)],
        query_retention=dict(dense_query=dense_query_ref,removed_after_numeric_audit=False),
        full_raw_field_export_retained=False,source_unchanged=True,native_execution=False,
        conversion_qualified=False,promoted=False)
    out=args.out/'reload-edges.json';out.write_text(json.dumps(report,indent=2)+'\n')
    io.ordinary_path(dense_query,(args.out,));io.require(io.pin(dense_query)==dense_query_ref,'Dense query changed')
    subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:RELOAD_QUERY -ErrorAction Stop'],
        env={**os.environ,'RELOAD_QUERY':str(dense_query)},check=True,capture_output=True)
    report['query_retention']['removed_after_numeric_audit']=not dense_query.exists()
    out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(reload_edges=len(edges),eventless=len(report['eventless_reload_edges']),
        snapshots=len(states),unmatched_events=len(report['original_event_without_exact_flag_edge']))))


if __name__=='__main__':main()

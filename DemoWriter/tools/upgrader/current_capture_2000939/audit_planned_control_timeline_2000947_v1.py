"""Read actual recorded weapon transitions from an owned scheduled control.

Live console-clock hints choose generous windows only. Actual held identity,
item and gameplay state come from recorded entity fields on explicit packet
ticks; no fitted clock offset or replay-accuracy claim is made.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import subprocess
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_toolset_v1 import Toolset
from ..checkpoint_field_observations_v1 import reconcile
from ..demo_file_io_v1 import pin_demo
from ..audit_external_player_state_v1 import class_id
from ..audit_running_pose_v1 import packet_server_clock,resident_path,observed_weapon_classes
from ..external_cs2_upgrader_v1 import wire


def observed_transitions(rows):
    result=[];previous=None
    for row in rows:
        current=(row['active_wire_handle'],row['item'],row['gameplay_state'])
        if current!=previous:result.append(dict(row,opening_observation=previous is None))
        previous=current
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--control',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    cr,control=io.document(a.control);pr=control['planned_weapon_control'];plan_ref,plan=io.document(pr['plan']['path'])
    io.require(plan_ref==pr['plan']and control['schema']=='native-weapon-idle-control.2000947.v1'and
        control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0 and
        control['runtime_unchanged']and control['sources_unchanged']and pr['settings_restored']and
        pr['plan_unchanged']and pr['producer_unchanged'],'Closed successful owned planned control required')
    io.require(len(pr['windows'])==len(plan['cases'])*plan['repeats'],'Complete prescribed repetitions required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));source=control['recorded_demo']
    io.require(pin_demo(source['path'])==source,'Genuine control demo changed')
    data=Path(source['path']).read_bytes();packets=sorted({f[2]for f in wire.frames(data)if f[1]&~64 in(7,13)and f[2]>=2})
    clock=packet_server_clock(data,packets);by_label={label:tick for tick,label in clock.items()}
    io.require(len(by_label)==len(clock),'Unique explicit packet ticks required')
    checkpoint_labels={f[2]for f in wire.frames(data)if f[1]&~64==13}
    duplicate_evidence=[]
    schedules=[];wanted=set()
    for window in pr['windows']:
        hints=[r['observed_clock']['tick_candidate']for r in window['commands']]
        lo,hi=min(hints)-16,max(hints)+32
        labels=[label for tick,label in sorted(clock.items())if lo<=tick<=hi]
        io.require(labels and by_label[labels[0]]<=min(hints)and by_label[labels[-1]]>=max(hints),
                   'Recorded packets must bracket each live selection hint')
        schedules.append((window,labels));wanted.update(labels)
    local=control['local_player'];pawn=local['pawn_index'];serial=local['pawn_wire_handle']>>14
    cid=class_id(data,'CCSPlayerPawn');tools=Toolset()
    def fields(queries,kind):
        path=a.out.with_suffix('.'+kind+'-query.json');created=False
        try:
            with path.open('x',encoding='utf8',newline='')as f:
                created=True;json.dump(dict(queries=queries),f)
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(path)],timeout=180)
            io.require(len(raw)<16*1024**2,'Bounded source response required');
            rows,evidence=reconcile(json.loads(raw),checkpoint_labels)
            duplicate_evidence.extend(dict(phase=kind,**entry)for entry in evidence)
            return rows
        finally:
            if created and path.exists():
                io.ordinary_path(path,(io.SCRATCH,))
                subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:PLANNED_CONTROL_QUERY -ErrorAction Stop'],
                    env={**os.environ,'PLANNED_CONTROL_QUERY':str(path)},check=True,capture_output=True)
    def u32(value):
        io.require(value.startswith('U32(')and value.endswith(')'),'Explicit typed U32 field required');return int(value[4:-1])
    seed=fields([dict(tick=min(wanted),entity_id=pawn,serial=serial,class_id=cid,field_paths=[])],'pawn-seed')
    active_path=resident_path(seed,'m_hActiveWeapon')
    active_rows=fields([dict(tick=t,entity_id=pawn,serial=serial,class_id=cid,field_paths=[active_path])for t in sorted(wanted)],'active')
    active={r['tick']:u32(r['value'])for r in active_rows}
    io.require(len(active_rows)==len(active)==len(wanted)and set(active)==wanted,'Complete exact-generation held identity required')
    events=json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),source['path']],timeout=120))
    classes=observed_weapon_classes(events,set(active.values()));paths={}
    for handle,(cls,name)in sorted(classes.items()):
        first=min(t for t,h in active.items()if h==handle)
        seed=fields([dict(tick=first,entity_id=handle&0x3fff,serial=handle>>14,class_id=cls,field_paths=[])],f'weapon-{handle}')
        paths[handle]={key:resident_path(seed,key)for key in('m_iItemDefinitionIndex','m_iWeaponGameplayAnimState')}
    raw=fields([dict(tick=t,entity_id=h&0x3fff,serial=h>>14,class_id=classes[h][0],field_paths=list(paths[h].values()))for t,h in sorted(active.items())],'weapon-states')
    values=collections.defaultdict(dict)
    for r in raw:
        handle=(r['serial']<<14)|r['entity_id'];name=r['field_name'].rsplit('.',1)[-1];key=(r['tick'],handle)
        io.require(handle in paths and name in paths[handle]and r['field_path']==paths[handle][name]and name not in values[key],
                   'Unexpected or duplicate original weapon field')
        values[key][name]=u32(r['value'])
    rows={}
    for t,h in sorted(active.items()):
        v=values[t,h];io.require(set(v)==set(paths[h]),'Complete original weapon state required')
        rows[t]=dict(tick=t,server_tick=by_label[t],active_wire_handle=h,class_name=classes[h][1],
            item=v['m_iItemDefinitionIndex'],gameplay_state=v['m_iWeaponGameplayAnimState'])
    windows=[]
    for window,labels in schedules:
        selected=[rows[t]for t in labels]
        windows.append(dict(case=window['case'],repeat=window['repeat'],rows=selected,transitions=observed_transitions(selected),
            selection_hints_are_not_execution_ticks=True))
    tools.check_unchanged();io.require(io.pin(a.control)==cr and pin_demo(source['path'])==source and io.pin(plan_ref['path'])==plan_ref,'Control inputs changed')
    result=dict(schema='recorded-planned-control-timeline.2000947.v2',producer=io.pin(__file__),control=cr,plan=plan_ref,
        source=source,tools=tools.receipt(),windows=windows,total_distinct_packet_rows=len(rows),
        checkpoint_field_reconciliation=dict(producer=io.pin(Path(__file__).parents[1]/'checkpoint_field_observations_v1.py'),
            recorded_full_checkpoint_labels=sorted(checkpoint_labels),identical_repeated_fields=duplicate_evidence,
            conflicting_values_permitted=False,noncheckpoint_duplicates_permitted=False),
        offset_fitted=False,native_pose_qualified=False,source_replay_accuracy_qualified=False,conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),windows=[dict(case=w['case'],repeat=w['repeat'],transitions=w['transitions'])for w in windows])))
    return 0


if __name__=='__main__':raise SystemExit(main())

"""Inspect original packet motion and held-weapon transitions before control design.

No candidate or native runtime is changed. Packet displacement is not native
velocity or animation phase, and a weapon switch is not a conversion seam.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import resident_path, motion_value, source_kinematics, packet_server_clock
from .external_cs2_upgrader_v1 import wire
from .timing_signal_deltas_v1 import expand_signals

REQUIRED=('m_angEyeAngles','m_fFlags','m_iHealth','m_cellX','m_cellY','m_cellZ',
          'm_vecX','m_vecY','m_vecZ','m_angRotation')


def window_labels(packets,first,last):
    io.require(type(first)is int and type(last)is int and 2<=first<=last and last-first<=256,
               'Bounded positive source packet window required')
    selected=[t for t in packets if first<=t<=last]
    io.require(selected and selected[0]==first and selected[-1]==last,
               'Window endpoints must be observed source packet labels')
    earlier=[t for t in packets if t<first]
    io.require(earlier,'An original predecessor packet is required')
    return [earlier[-1],*selected]


def motion_rows(actor,labels,motion,clock,signals):
    io.require(set(labels)==set(motion)==set(clock)==set(signals),'Complete source window required')
    io.require(all(set(REQUIRED)<=set(motion[t])for t in labels),'Required source fields missing')
    rows=[]
    for previous,tick in zip(labels,labels[1:]):
        state=signals[tick];before=signals[previous]
        io.require(state['pawn']['m_hActiveWeapon']==state['handle']and state['weapon']is not None,
                   'Original source held identity must be explicit')
        io.require(state['pawn']['m_iHealth']==motion[tick]['m_iHealth'],
                   'Independent source health reads differ')
        rows.append(dict(tick=tick,previous_packet_label=previous,server_tick=clock[tick],
            previous_server_tick=clock[previous],source_motion=motion[tick],
            source_kinematics=source_kinematics(motion[tick],motion[previous],clock[tick]-clock[previous]),
            active_wire_handle=state['handle'],item=state['weapon']['m_iItemDefinitionIndex'],
            subclass=state['weapon']['m_nSubclassID'],weapon_changed=state['handle']!=before['handle'],
            source_scoped=state['pawn'].get('m_bIsScoped'),
            source_reload=state['weapon'].get('m_bInReload')))
    return dict(actor=actor,rows=rows,missing_packet_labels=sorted(set(range(labels[1],labels[-1]+1))-set(labels[1:])),
        packet_displacement_is_native_velocity=False,native_pose_phase_qualified=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--signals',type=Path,required=True)
    p.add_argument('--scope',type=int,nargs=3,action='append',metavar=('PAWN','FIRST','LAST'),required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    sr,signals=io.document(a.signals);source=signals['source']
    io.require(signals['schema']=='legacy-timing-signals.v1'and pin_demo(source['path'])==source,
               'Pinned original timing signals/demo required')
    io.require(1<=len(a.scope)<=10 and len({x[0]for x in a.scope})==len(a.scope),'Distinct bounded actor scopes required')
    data=Path(source['path']).read_bytes();cid=class_id(data,'CCSPlayerPawn')
    packets=sorted({f[2]for f in wire.frames(data)if f[1]&~64 in(7,13)and f[2]>=2})
    prepared=[];refs=[];seed=[]
    for pawn,first,last in a.scope:
        entries=[x for x in signals['actors']if x['actor']['pawn']==pawn]
        io.require(len(entries)==1,'One exact original pawn generation required')
        entry=entries[0];actor=entry['actor'];ref,values=io.document(entry['signals']['path'])
        io.require(ref==entry['signals']and values['actor']==actor,'Original actor signals differ');refs.append(ref)
        labels=window_labels(packets,first,last)
        states={r['tick']:r for r in expand_signals(values['changes'],sorted(set(labels)|{r['tick']for r in values['changes']}))if r['tick']in labels}
        prepared.append((actor,labels,states))
        seed.append(dict(tick=labels[0],entity_id=pawn,serial=actor['pawn_wire']>>14,class_id=cid,field_paths=[]))
    tools=Toolset();queries=[];paths={}
    def read_fields(query,kind):
        path=a.out.with_suffix('.'+kind+'-query.json')
        created=False
        try:
            with path.open('x',encoding='utf8',newline='')as f:
                created=True
                json.dump(dict(queries=query),f)
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(path)],timeout=180)
            io.require(len(raw)<16*1024**2,'Bounded source field response required')
            return json.loads(raw)
        finally:
            if created and path.exists():
                io.ordinary_path(path,(io.SCRATCH,))
                subprocess.run(['powershell.exe','-NoProfile','-Command',
                    'Remove-Item -LiteralPath $env:SOURCE_MOTION_QUERY -ErrorAction Stop'],
                    env={**os.environ,'SOURCE_MOTION_QUERY':str(path)},check=True,capture_output=True)
    seeds=read_fields(seed,'seed')
    for actor,labels,states in prepared:
        pawn=actor['pawn'];fields=[r for r in seeds if r['entity_id']==pawn and r['serial']==actor['pawn_wire']>>14]
        selected={name:resident_path([r for r in fields if 'CBodyComponent'in r['field_name']]if name.startswith(('m_cell','m_vec'))or name=='m_angRotation'else fields,name)for name in REQUIRED}
        duck=resident_path(fields,'m_flDuckAmount',optional=True)
        if duck is not None:selected['m_flDuckAmount']=duck
        paths[pawn]=selected
        queries.extend(dict(tick=t,entity_id=pawn,serial=actor['pawn_wire']>>14,class_id=cid,field_paths=list(selected.values()))for t in labels)
    rows=read_fields(queries,'motion');lookup=collections.defaultdict(dict)
    for row in rows:
        pawn=row['entity_id'];name=row['field_name'].rsplit('.',1)[-1]
        io.require(pawn in paths and name in paths[pawn]and row['field_path']==paths[pawn][name],
                   'Unexpected source motion field')
        key=(pawn,row['serial'],row['tick']);io.require(name not in lookup[key],'Duplicate source field')
        lookup[key][name]=motion_value(name,row['value'])
    windows=[]
    for actor,labels,states in prepared:
        ticks=packet_server_clock(data,labels);clock={label:tick for tick,label in ticks.items()}
        io.require(len(clock)==len(ticks),'One explicit server tick per selected packet label required')
        motion={t:lookup[actor['pawn'],actor['pawn_wire']>>14,t]for t in labels}
        io.require(all(set(v)==set(paths[actor['pawn']])for v in motion.values()),'Incomplete source fields')
        windows.append(motion_rows(actor,labels,motion,clock,states))
    tools.check_unchanged()
    io.require(pin_demo(source['path'])==source and all(io.pin(r['path'])==r for r in[sr,*refs]),'Original inputs changed')
    report=dict(schema='original-source-motion-windows.v1',producer=io.pin(__file__),source=source,
        signals=sr,actor_signals=refs,tools=tools.receipt(),scopes=a.scope,source_field_paths=paths,windows=windows,
        native_runtime_launched=False,offset_fitted=False,conversion_qualified=False,promoted=False,
        limitations='Exact original packet snapshots only. Displacement uses recorded server-tick differences. No interpolation, native velocity, source-pose accuracy or engine/body-clock synchronization is inferred.')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),windows=[dict(pawn=w['actor']['pawn'],rows=len(w['rows']),switches=[r['tick']for r in w['rows']if r['weapon_changed']])for w in windows])))
    return 0


if __name__=='__main__':raise SystemExit(main())

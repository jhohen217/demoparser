"""Join running poses to source weapon identity and recorded weapon actions.

Offset scores never rewrite source labels. Encoded weapon gameplay-state age
is not asserted to be clip sampler time or original 14055 animation ground truth.
"""
import argparse
import bisect
import collections
import json
import math
import os
from pathlib import Path
import subprocess
import uuid

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_external_player_state_v1 import class_id
from .external_cs2_upgrader_v1 import wire,payload,one_field
from .current_toolset_v1 import Toolset
from .numeric_report_io_v2 import document as numeric_document
from .demo_file_io_v1 import pin_demo
from .motion_report_projection_v1 import project
from .component_seam_epoch_proof_v6 import load as load_component_epochs
from .checkpoint_field_observations_v1 import reconcile
from .audit_component_state_epochs_v1 import declared_interval


def resident_path(rows, suffix, *, optional=False):
    paths={tuple(r['field_path']) for r in rows if r['field_name'].endswith('.'+suffix)}
    io.require(len(paths)==1 or optional and not paths, 'Unique resident field required: '+suffix)
    return list(next(iter(paths))) if paths else None


def observed_weapon_classes(events, handles):
    result={}
    for handle in handles:
        identities={(e['class_id'],e['class_name']) for e in events if e['kind']=='create' and
                    e['entity']==handle&0x3fff and e['serial']==handle>>14}
        io.require(len(identities)==1,'Unique exact-generation weapon class required')
        result[handle]=next(iter(identities))
    return result


def state_phases(active, states):
    phases={};previous=None;start=None
    for tick,handle in sorted(active.items()):
        state=states.get((tick,handle&0x3fff,handle>>14))
        identity=(handle,state)
        if identity!=previous:start=tick
        if state is not None:phases[tick]=(state,start)
        previous=identity
    return phases


def snapshot_label(ticks,label):
    """A logical playback label can fall between recorded packet snapshots."""
    at=bisect.bisect_right(ticks,label)-1
    return ticks[at] if at>=0 else None


def source_state_label(row,ticks,packet_clock,mode,offset=0):
    """Select an explicit recorded clock; offsets are diagnostic only."""
    if mode=='demo-readhead':
        label=row['demo_label']+offset
        return snapshot_label(ticks,label)if ticks[0]<=label<=ticks[-1]else None
    io.require(mode=='native-global','Explicit source-state clock required')
    server_ticks=sorted(packet_clock);tick=row['client_tick']+offset
    if tick<server_ticks[0]or tick>server_ticks[-1]:return None
    return snapshot_label(ticks,packet_clock[snapshot_label(server_ticks,tick)])


def packet_server_clock(data,labels):
    """Map explicit recorded CSVCMsg_Tick values, not a fitted clock offset."""
    selected=set(labels);result={}
    for frame in wire.frames(data):
        kind=frame[1]&~64;label=frame[2]
        if kind not in (7,13) or label not in selected:continue
        packet=one_field(payload(frame),2) if kind==13 else payload(frame)
        ticks=[v for m in wire.messages(one_field(packet,3)) if m[0]==4
               for n,w,v,_ in wire.fields(m[1]) if n==1 and w==0]
        io.require(len(ticks)==1 and type(ticks[0]) is int and 0<=ticks[0]<1<<32,
                   'One explicit recorded packet server tick required')
        tick=ticks[0]
        io.require(tick not in result or result[tick]==label,'Ambiguous server tick/packet label mapping')
        result[tick]=label
    io.require(result,'Recorded packet server-clock mapping required')
    ordered=sorted(result.items(),key=lambda p:p[1])
    io.require(all(a[0]<=b[0] for a,b in zip(ordered,ordered[1:])),
               'Source packet-clock epochs require separate handling')
    return result


def motion_value(name,value):
    if name in ('m_angEyeAngles','m_angRotation'):
        io.require(value.startswith('VecXYZ(') and value.endswith(')'),'Recorded eye-angle vector required')
        result=json.loads(value[7:-1])
        io.require(isinstance(result,list) and len(result)==3 and
                   all(type(x) in (int,float) and math.isfinite(x) and abs(x)<=360 for x in result),
                   'Finite three-component eye angles required')
        return result
    kind='F32' if name in ('m_flDuckAmount','m_vecX','m_vecY','m_vecZ') else 'I32' if name=='m_iHealth' else 'U32'
    io.require(value.startswith(kind+'(') and value.endswith(')'),'Typed source motion field required')
    result=float(value[len(kind)+1:-1]) if kind=='F32' else int(value[len(kind)+1:-1])
    io.require(math.isfinite(result),'Finite source motion value required')
    if name=='m_flDuckAmount':io.require(-.001<=result<=1.001,'Bounded source duck amount required')
    return result


def source_kinematics(current,previous,elapsed_ticks):
    """Recorded world motion, independent of first-per-display-label bone sampling."""
    io.require(type(elapsed_ticks) is int and elapsed_ticks>0,'Positive source packet tick interval required')
    def origin(row):return [row['m_cell'+axis]*512-16384+row['m_vec'+axis] for axis in 'XYZ']
    now,before=origin(current),origin(previous);delta=[x-y for x,y in zip(now,before)]
    horizontal=math.hypot(*delta[:2]);heading=math.degrees(math.atan2(delta[1],delta[0]))
    return dict(origin=now,previous_origin=before,elapsed_server_ticks=elapsed_ticks,
        eye_angle_max_step_per_server_tick=max(abs((a-b+180)%360-180)for a,b in
            zip(current['m_angEyeAngles'][:2],previous['m_angEyeAngles'][:2]))/elapsed_ticks,
        body_yaw_change_degrees=(current['m_angRotation'][1]-previous['m_angRotation'][1]+180)%360-180,
        eye_yaw_change_degrees=(current['m_angEyeAngles'][1]-previous['m_angEyeAngles'][1]+180)%360-180,
        duck_amount_change=current['m_flDuckAmount']-previous['m_flDuckAmount']
            if 'm_flDuckAmount' in current and 'm_flDuckAmount' in previous else None,
        planar_step_per_server_tick=horizontal/elapsed_ticks,
        world_step_per_server_tick=math.dist(now,before)/elapsed_ticks,
        movement_relative_body_degrees=(heading-current['m_angRotation'][1]+180)%360-180 if horizontal>.001 else None,
        movement_relative_eye_degrees=(heading-current['m_angEyeAngles'][1]+180)%360-180 if horizontal>.001 else None)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('observation',type=Path)
    parser.set_defaults(reader=None)
    parser.add_argument('--motion-fields',action='store_true',help='Join exact source eye angles, flags, duck amount and health where resident')
    parser.add_argument('--kinematic-fields',action='store_true',help='With motion fields, derive movement from recorded body origins and packet tick intervals')
    parser.add_argument('--recipe-epochs',type=Path,required=True)
    parser.add_argument('--component-state',type=Path,required=True)
    parser.add_argument('--state-clock',choices=['component-epoch'],default='component-epoch',
                        help='Separate body-recipe and typed live-component epochs; fit no offset')
    parser.set_defaults(label_range=None)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.kinematic_fields and args.motion_fields and args.label_range is None,
               'Complete unfiltered source motion and kinematics required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    ref,observation=numeric_document(args.observation)
    io.require(observation['state']=='observations_collected' and observation['owned_process_closed'] and
               observation['runtime_unchanged'] and observation['source_unchanged'] and observation['alias_removed'],
               'Successful closed owned playback required')
    roster_ref,roster=io.document(observation['source_roster']['path'])
    io.require(roster_ref==observation['source_roster'],'Source roster/recording changed')
    genuine_schemas={'owned-readonly-genuine-control-playback.'+version+'.v1'
                     for version in ('2000943','2000945','2000946')}
    source=roster['recorded_demo'] if observation['schema'] in genuine_schemas else roster['source']
    io.require(pin_demo(source['path'])==source and pin_demo(observation['demo']['path'])==observation['demo'],
               'Source or candidate changed')
    samples=[row for window in observation['running_windows'] for row in window['rows']]
    all_sample_count=len(samples)
    bindings,epoch_proof=load_component_epochs(ref,observation,args.recipe_epochs,args.component_state)
    io.require(observation['label_boundaries']and len(bindings)==len(samples),'Complete native boundary sampling required')
    binding_by_row={id(row):binding for row,binding in zip(samples,bindings)}
    if args.label_range:
        low,high=args.label_range
        io.require(2<=low<=high,'Ordered positive audit label range required')
        samples=[row for row in samples if low<=row['demo_label']<=high]
    io.require(samples and all(window['paused_end_clock_matches_console'] for window in observation['running_windows']),
               'Running samples with console-calibrated ending clocks required')
    handles={(row['pawn'],row['pawn_wire_handle']) for row in samples}
    io.require(len(handles)==1,'One exact source pawn generation required')
    pawn,handle=next(iter(handles));maximum=max(max(row['demo_label']for row in samples),max(b['component_packet_label']for b in bindings))
    data=Path(source['path']).read_bytes()
    ticks=sorted({f[2] for f in wire.frames(data) if f[1]&~64 in (7,13) and 2<=f[2]<=maximum+2})
    io.require(ticks,'Recorded source packet snapshots required')
    original_clock=packet_server_clock(data,ticks)
    io.require(declared_interval(data)[0]==epoch_proof['declared_server_interval']and
        all(original_clock.get(b['body_server_tick'])==b['body_packet_label']and
            original_clock.get(b['component_server_tick'])==b['component_packet_label']for b in bindings),
        'Original and observed packet clocks must agree for both exact epochs')
    checkpoint_cache={};duplicate_fields=[]
    toolset=Toolset();reader=args.reader or toolset.tool('audit-entity-fields')
    tools=[io.pin(reader),io.pin(toolset.tool('inspect-entity-events'))]

    def raw_audit(queries,demo=source['path']):
        query=io.SCRATCH/('running-pose-fields-'+uuid.uuid4().hex+'.json')
        created=False
        try:
            with query.open('x',encoding='utf8') as stream:
                created=True
                json.dump(dict(queries=queries),stream)
            raw=subprocess.check_output([str(reader),demo,str(query)],timeout=180)
        finally:
            if created and query.exists():
                io.ordinary_path(query,(io.SCRATCH,))
                subprocess.run(['powershell.exe','-NoProfile','-Command',
                                'Remove-Item -LiteralPath $env:RUNNING_POSE_QUERY -ErrorAction Stop'],
                               env={**os.environ,'RUNNING_POSE_QUERY':str(query)},check=True,capture_output=True)
        io.require(len(raw)<16*1024**2,'Bounded field audit required')
        if demo not in checkpoint_cache:
            checkpoint_cache[demo]={f[2]for f in wire.frames(Path(demo).read_bytes())if f[1]&~64==13}
        values,evidence=reconcile(json.loads(raw),checkpoint_cache[demo])
        duplicate_fields.extend(dict(demo=demo,**entry)for entry in evidence)
        return values

    def audit(queries,demo=source['path']):
        lookup={}
        for row in raw_audit(queries,demo):
            key=(row['tick'],row['entity_id'],row['serial'])
            io.require(row['value'].startswith('U32('),'Typed source value required')
            value=int(row['value'][4:-1])
            io.require(key not in lookup or lookup[key]==value,'Conflicting exact-lifetime source values')
            lookup[key]=value
        io.require(set(lookup)=={(q['tick'],q['entity_id'],q['serial']) for q in queries},'Complete source query coverage required')
        return lookup

    pawn_class=class_id(data,'CCSPlayerPawn')
    active_path=resident_path(raw_audit([dict(tick=ticks[0],entity_id=pawn,serial=handle>>14,
                                            class_id=pawn_class,field_paths=[])]),'m_hActiveWeapon')
    active_rows=audit([dict(tick=t,entity_id=pawn,serial=handle>>14,class_id=pawn_class,field_paths=[active_path]) for t in ticks])
    active={t:v for (t,_,_),v in active_rows.items()}
    weapon_handles={row['active_weapon_wire_handle'] for row in samples}
    states={};state_paths={};unknown_state=[]
    # 14055 has no m_iWeaponGameplayAnimState. Read the observed candidate's
    # encoded actions explicitly; never present those as original ground truth.
    action_demo=observation['demo']
    events=json.loads(subprocess.check_output([str(toolset.tool('inspect-entity-events')),action_demo['path']],timeout=120))
    classes=observed_weapon_classes(events,weapon_handles)
    action_data=data if action_demo==source else Path(action_demo['path']).read_bytes()
    packet_clock=packet_server_clock(action_data,ticks)
    def state_label(row,offset=0):
        label=binding_by_row[id(row)]['component_packet_label']+offset
        return snapshot_label(ticks,label)if ticks[0]<=label<=ticks[-1]else None
    for h,(cls,name) in sorted(classes.items()):
        first=snapshot_label(ticks,min(r['demo_label'] for r in samples if r['active_weapon_wire_handle']==h))
        io.require(first is not None,'Observed weapon has no preceding source packet snapshot')
        fields=raw_audit([dict(tick=first,entity_id=h&0x3fff,serial=h>>14,class_id=cls,field_paths=[])],action_demo['path'])
        path=resident_path(fields,'m_iWeaponGameplayAnimState',optional=True)
        if path is None:unknown_state.append(dict(wire_handle=h,class_name=name,reason='No resident gameplay-state field at first observed label'))
        else:state_paths[h]=path
    queries=[dict(tick=t,entity_id=h&0x3fff,serial=h>>14,class_id=classes[h][0],field_paths=[state_paths[h]])
             for t,h in active.items() if h in state_paths]
    if queries:states=audit(queries,action_demo['path'])
    phase=state_phases(active,states)
    motion={};motion_paths={};missing_motion=[];kinematics={}
    if args.motion_fields:
        labels={binding_by_row[id(r)]['body_packet_label']for r in samples}
        io.require(None not in labels,'A source snapshot must precede every observed label')
        labels=sorted(labels)
        seed=raw_audit([dict(tick=labels[0],entity_id=pawn,serial=handle>>14,class_id=pawn_class,field_paths=[])])
        for name in ['m_angEyeAngles','m_fFlags','m_flDuckAmount','m_iHealth']:
            path=resident_path(seed,name,optional=True)
            if path is None:missing_motion.append(name)
            else:motion_paths[name]=path
        if args.kinematic_fields:
            bodies=[r for r in seed if 'CBodyComponent' in r['field_name']]
            for name in ['m_cellX','m_cellY','m_cellZ','m_vecX','m_vecY','m_vecZ','m_angRotation']:
                motion_paths[name]=resident_path(bodies,name)
            predecessors={t:snapshot_label(ticks,t-1) for t in labels}
            labels=sorted(set(labels)|{t for t in predecessors.values() if t is not None})
        if motion_paths:
            rows=raw_audit([dict(tick=t,entity_id=pawn,serial=handle>>14,class_id=pawn_class,
                                 field_paths=list(motion_paths.values())) for t in labels])
            for row in rows:
                name=row['field_name'].rsplit('.',1)[-1]
                io.require(name in motion_paths and row['field_path']==motion_paths[name]and
                    row['entity_id']==pawn and row['serial']==handle>>14 and row['class_id']==pawn_class,
                    'Unexpected source motion field or generation')
                motion.setdefault(row['tick'],{})[name]=motion_value(name,row['value'])
            io.require(set(motion)==set(labels) and all(set(v)==set(motion_paths) for v in motion.values()),
                       'Complete source motion-field coverage required')
            if args.kinematic_fields:
                source_clock={label:tick for tick,label in packet_server_clock(data,ticks).items()}
                for tick,previous in predecessors.items():
                    if previous is not None:
                        kinematics[tick]=source_kinematics(motion[tick],motion[previous],source_clock[tick]-source_clock[previous])
    offsets={};presentation_offsets={}
    for offset in range(-2,3):
        counts=collections.Counter();presentation=collections.Counter()
        for row in samples:
            expected=active.get(state_label(row,offset))
            counts['missing' if expected is None else 'match' if expected==row['active_weapon_wire_handle'] else 'mismatch']+=1
            expected=active.get(snapshot_label(ticks,row['demo_label']+offset))
            presentation['missing' if expected is None else 'match' if expected==row['active_weapon_wire_handle'] else 'mismatch']+=1
        offsets[str(offset)]=dict(counts)
        presentation_offsets[str(offset)]=dict(presentation)
    annotated=[]
    for row in samples:
        tick=row['demo_label'];snapshot=state_label(row);expected=active.get(snapshot)
        body_label=binding_by_row[id(row)]['body_packet_label']
        result=dict(row,source_active_weapon_wire_handle=expected,
                    source_snapshot_label=snapshot,source_body_snapshot_label=body_label,
                    source_body_packet_active_weapon_wire_handle=active.get(body_label),
                    source_body_packet_active_weapon_matches=active.get(body_label)==row['active_weapon_wire_handle'],
                    source_active_weapon_matches=expected==row['active_weapon_wire_handle'])
        if snapshot in phase and expected==row['active_weapon_wire_handle']:
            state,start=phase[snapshot]
            result.update(recorded_weapon_class=classes[expected][1],recorded_weapon_gameplay_state=state,
                          recorded_weapon_state_or_equip_start=start,recorded_weapon_state_or_equip_age_ticks=snapshot-start)
            if classes[expected][1]=='CWeaponMP9':
                result.update(recorded_mp9_gameplay_state=state,recorded_mp9_state_or_equip_start=start,
                              recorded_mp9_state_or_equip_age_ticks=snapshot-start)
        if args.motion_fields:result['source_motion']=motion.get(body_label,{})
        if args.kinematic_fields:result['source_kinematics']=kinematics.get(body_label)
        annotated.append(result)
    io.require(io.pin(args.observation)==ref and all(io.pin(t['path'])==t for t in tools),'Audit inputs changed')
    toolset.check_unchanged()
    report=dict(schema='running-native-component-seam-audit.v2',producer=io.pin(__file__),observation=ref,
                source=source,candidate=observation['demo'],action_state_demo=action_demo,tools=tools,
                epoch_proof=epoch_proof,
                checkpoint_reconciler=io.pin(Path(__file__).with_name('checkpoint_field_observations_v1.py')),
                identical_checkpoint_fields=duplicate_fields,
                toolset=toolset.receipt(),unknown_weapon_gameplay_states=unknown_state,rows=annotated,
                observed_weapon_classes=[dict(wire_handle=h,class_id=c,class_name=n) for h,(c,n) in sorted(classes.items())],
                recorded_weapon_state_transitions=[dict(tick=t,wire_handle=active[t],
                    class_name=classes[active[t]][1],state=state) for t,(state,start) in sorted(phase.items()) if t==start],
                accepted_frames=len(samples),unique_labels=len({r['demo_label'] for r in samples}),
                identity_offset_scores=offsets,observer_target_bracketed_frames=sum(bool(r.get('observer_target_bracketed')) for r in samples),
                source_state_join='Body motion uses the exact resident recipe packet. Live identity and encoded gameplay state use independently typed pawn/weapon simulation time and explicit recorded packet clocks. Original and candidate clocks must agree. No offset fitted.',
                source_clock_kind='exact_recipe_body_and_typed_component_identity',
                diagnostic_offset_clock=args.state_clock,
                source_clock_added_offset=0,presentation_label_offset_scores=presentation_offsets,
                frames_saved=0,native_animation_phase_qualified=False,renderer_submission_qualified=False,
                conversion_qualified=False,promoted=False,
                limitations='Sampled cached poses. Offset scores do not establish packet/animation phase. Gameplay state age is not clip time; no automatic seam threshold or full-demo pose pass is implied.')
    report.update(audited_label_range=args.label_range,total_observation_frames=all_sample_count,
                  excluded_observation_frames=all_sample_count-len(samples))
    if args.motion_fields:report.update(source_motion_field_paths=motion_paths,missing_source_motion_fields=missing_motion)
    if args.kinematic_fields:report['source_kinematics_method']='Recorded CBodyComponent cell*512-16384+offset; differences divided by explicit source CSVCMsg_Tick intervals. Not a renderer pose-phase measurement.'
    for key in('recipe_epochs','component_state','loaded_primitives'):
        io.require(io.pin(epoch_proof[key]['path'])==epoch_proof[key],'Epoch input changed')
    report=project(report,observation)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps({k:report[k] for k in ('accepted_frames','unique_labels','identity_offset_scores','observer_target_bracketed_frames')}))
    return 0 if not offsets['0'].get('missing',0) and not offsets['0'].get('mismatch',0) else 1


if __name__=='__main__':raise SystemExit(main())

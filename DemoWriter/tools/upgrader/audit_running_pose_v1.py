"""Join running poses to source weapon identity and recorded weapon actions.

Offset scores never rewrite source labels. Encoded weapon gameplay-state age
is not asserted to be clip sampler time or original 14055 animation ground truth.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import tempfile

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_external_player_state_v1 import class_id
from .external_cs2_upgrader_v1 import wire
from .current_toolset_v1 import Toolset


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


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('observation',type=Path)
    parser.add_argument('--reader',type=Path,help='Explicit historical reader override; otherwise use the reviewed current toolset')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    ref,observation=io.document(args.observation)
    io.require(observation['state']=='observations_collected' and observation['owned_process_closed'] and
               observation['runtime_unchanged'] and observation['source_unchanged'] and observation['alias_removed'],
               'Successful closed owned playback required')
    roster_ref,roster=io.document(observation['source_roster']['path'])
    io.require(roster_ref==observation['source_roster'],'Source roster/recording changed')
    source=roster['recorded_demo'] if observation['schema']=='owned-readonly-genuine-control-playback.2000943.v1' else roster['source']
    io.require(io.pin(source['path'])==source and io.pin(observation['demo']['path'])==observation['demo'],
               'Source or candidate changed')
    samples=[row for window in observation['running_windows'] for row in window['rows']]
    io.require(samples and all(window['paused_end_clock_matches_console'] for window in observation['running_windows']),
               'Running samples with console-calibrated ending clocks required')
    handles={(row['pawn'],row['pawn_wire_handle']) for row in samples}
    io.require(len(handles)==1,'One exact source pawn generation required')
    pawn,handle=next(iter(handles));maximum=max(row['demo_label'] for row in samples)
    data=Path(source['path']).read_bytes()
    ticks=sorted({f[2] for f in wire.frames(data) if f[1]&~64==7 and 2<=f[2]<=maximum+2})
    toolset=Toolset();reader=args.reader or toolset.tool('audit-entity-fields')
    tools=[io.pin(reader),io.pin(toolset.tool('inspect-entity-events'))]

    def raw_audit(queries,demo=source['path']):
        with tempfile.TemporaryDirectory(prefix='running-pose-fields-',dir=io.SCRATCH) as temp:
            query=Path(temp)/'query.json';query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
            raw=subprocess.check_output([str(reader),demo,str(query)],timeout=180)
        io.require(len(raw)<16*1024**2,'Bounded field audit required')
        return json.loads(raw)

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
    for h,(cls,name) in sorted(classes.items()):
        first=min(r['demo_label'] for r in samples if r['active_weapon_wire_handle']==h)
        fields=raw_audit([dict(tick=first,entity_id=h&0x3fff,serial=h>>14,class_id=cls,field_paths=[])],action_demo['path'])
        path=resident_path(fields,'m_iWeaponGameplayAnimState',optional=True)
        if path is None:unknown_state.append(dict(wire_handle=h,class_name=name,reason='No resident gameplay-state field at first observed label'))
        else:state_paths[h]=path
    queries=[dict(tick=t,entity_id=h&0x3fff,serial=h>>14,class_id=classes[h][0],field_paths=[state_paths[h]])
             for t,h in active.items() if h in state_paths]
    if queries:states=audit(queries,action_demo['path'])
    phase=state_phases(active,states)
    offsets={}
    for offset in range(-2,3):
        counts=collections.Counter()
        for row in samples:
            expected=active.get(row['demo_label']+offset)
            counts['missing' if expected is None else 'match' if expected==row['active_weapon_wire_handle'] else 'mismatch']+=1
        offsets[str(offset)]=dict(counts)
    annotated=[]
    for row in samples:
        tick=row['demo_label'];expected=active.get(tick)
        result=dict(row,source_active_weapon_wire_handle=expected,
                    source_active_weapon_matches=expected==row['active_weapon_wire_handle'])
        if tick in phase and expected==row['active_weapon_wire_handle']:
            state,start=phase[tick]
            result.update(recorded_weapon_class=classes[expected][1],recorded_weapon_gameplay_state=state,
                          recorded_weapon_state_or_equip_start=start,recorded_weapon_state_or_equip_age_ticks=tick-start)
            if classes[expected][1]=='CWeaponMP9':
                result.update(recorded_mp9_gameplay_state=state,recorded_mp9_state_or_equip_start=start,
                              recorded_mp9_state_or_equip_age_ticks=tick-start)
        annotated.append(result)
    io.require(io.pin(args.observation)==ref and all(io.pin(t['path'])==t for t in tools),'Audit inputs changed')
    toolset.check_unchanged()
    report=dict(schema='running-native-source-weapon-audit.v1',producer=io.pin(__file__),observation=ref,
                source=source,candidate=observation['demo'],action_state_demo=action_demo,tools=tools,
                toolset=toolset.receipt(),unknown_weapon_gameplay_states=unknown_state,rows=annotated,
                observed_weapon_classes=[dict(wire_handle=h,class_id=c,class_name=n) for h,(c,n) in sorted(classes.items())],
                recorded_weapon_state_transitions=[dict(tick=t,wire_handle=active[t],
                    class_name=classes[active[t]][1],state=state) for t,(state,start) in sorted(phase.items()) if t==start],
                accepted_frames=len(samples),unique_labels=len({r['demo_label'] for r in samples}),
                identity_offset_scores=offsets,observer_target_bracketed_frames=sum(bool(r.get('observer_target_bracketed')) for r in samples),
                frames_saved=0,native_animation_phase_qualified=False,renderer_submission_qualified=False,
                conversion_qualified=False,promoted=False,
                limitations='Sampled cached poses. Offset scores do not establish packet/animation phase. Gameplay state age is not clip time; no automatic seam threshold or full-demo pose pass is implied.')
    args.out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:report[k] for k in ('accepted_frames','unique_labels','identity_offset_scores','observer_target_bracketed_frames')}))
    return 0 if not offsets['0'].get('missing',0) and not offsets['0'].get('mismatch',0) else 1


if __name__=='__main__':raise SystemExit(main())

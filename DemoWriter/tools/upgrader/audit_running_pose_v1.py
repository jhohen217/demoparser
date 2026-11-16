"""Join compact running poses to source weapon identity and recorded MP9 actions.

Offset scores describe observed timing; they never rewrite or silently shift
source labels. MP9 gameplay-state age is not asserted to be clip sampler time.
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


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('observation',type=Path)
    parser.add_argument('--reader',type=Path,required=True)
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
    writer=io.ROOT/'DemoWriter/target/release/demo-writer.exe'
    tools=[io.pin(writer),io.pin(args.reader)]

    def field_path(cls,suffix,demo=source['path']):
        raw=subprocess.check_output([str(writer),'class-paths','--class',cls,demo],timeout=120,text=True)
        paths=[json.loads(v) for k,v in (line.split('\t',1) for line in raw.splitlines()) if k.endswith('.'+suffix)]
        io.require(len(paths)==1,'Unique source field path required: '+cls+'.'+suffix)
        return paths[0]

    def audit(queries,demo=source['path']):
        with tempfile.TemporaryDirectory(prefix='running-pose-fields-',dir=io.SCRATCH) as temp:
            query=Path(temp)/'query.json';query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
            raw=subprocess.check_output([str(args.reader),demo,str(query)],timeout=180)
        io.require(len(raw)<16*1024**2,'Bounded field audit required')
        lookup={}
        for row in json.loads(raw):
            key=(row['tick'],row['entity_id'],row['serial'])
            io.require(row['value'].startswith('U32('),'Typed source value required')
            value=int(row['value'][4:-1])
            io.require(key not in lookup or lookup[key]==value,'Conflicting exact-lifetime source values')
            lookup[key]=value
        io.require(set(lookup)=={(q['tick'],q['entity_id'],q['serial']) for q in queries},'Complete source query coverage required')
        return lookup

    pawn_class=class_id(data,'CCSPlayerPawn');active_path=field_path('CCSPlayerPawn','m_hActiveWeapon')
    active_rows=audit([dict(tick=t,entity_id=pawn,serial=handle>>14,class_id=pawn_class,field_paths=[active_path]) for t in ticks])
    active={t:v for (t,_,_),v in active_rows.items()}
    mp9_handles={row['active_weapon_wire_handle'] for row in samples if '/mp9/' in row['weapon_model']}
    states={};phase={}
    # 14055 has no m_iWeaponGameplayAnimState. Read the observed candidate's
    # encoded actions explicitly; never present those as original ground truth.
    action_demo=observation['demo']
    if mp9_handles:
        mp9_class=class_id(Path(action_demo['path']).read_bytes(),'CWeaponMP9')
        state_path=field_path('CWeaponMP9','m_iWeaponGameplayAnimState',action_demo['path'])
        states=audit([dict(tick=t,entity_id=h&0x3fff,serial=h>>14,class_id=mp9_class,field_paths=[state_path])
                      for t,h in active.items() if h in mp9_handles],action_demo['path'])
        last=None;start=None
        for t,h in sorted(active.items()):
            value=states.get((t,h&0x3fff,h>>14));current=(h,value)
            if current!=last:start=t
            if value is not None:phase[t]=(value,start)
            last=current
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
            result.update(recorded_mp9_gameplay_state=state,recorded_mp9_state_or_equip_start=start,
                          recorded_mp9_state_or_equip_age_ticks=tick-start)
        annotated.append(result)
    io.require(io.pin(args.observation)==ref and all(io.pin(t['path'])==t for t in tools),'Audit inputs changed')
    report=dict(schema='running-native-source-weapon-audit.v1',producer=io.pin(__file__),observation=ref,
                source=source,candidate=observation['demo'],action_state_demo=action_demo,tools=tools,rows=annotated,
                accepted_frames=len(samples),unique_labels=len({r['demo_label'] for r in samples}),
                identity_offset_scores=offsets,observer_target_bracketed_frames=sum(bool(r.get('observer_target_bracketed')) for r in samples),
                frames_saved=0,native_animation_phase_qualified=False,renderer_submission_qualified=False,
                conversion_qualified=False,promoted=False,
                limitations='Sampled cached poses. Offset scores do not establish packet/animation phase. Gameplay state age is not clip time; no automatic seam threshold or full-demo pose pass is implied.')
    args.out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:report[k] for k in ('accepted_frames','unique_labels','identity_offset_scores','observer_target_bracketed_frames')}))
    return 0 if not offsets['0'].get('missing',0) and not offsets['0'].get('mismatch',0) else 1


if __name__=='__main__':raise SystemExit(main())

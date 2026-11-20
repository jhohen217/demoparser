"""Bind old-demo weapon actions to exact resident player/weapon generations.

Modern gameplay-animation fields are not assumed to exist. Source events,
completed packet snapshots and the original weapon timeline are retained as
separate evidence. A predecessor weapon may be the throw operand even when the
completed event packet has already switched to a knife. Unresolved operands
are reported, never replaced with a nearby player or weapon.
"""
import argparse
import bisect
import collections
import csv
import json
import math
import mmap
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire,payload,one_field,source_weapon_events
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import interval_from_source
from .installed_item_models_v1 import item_models
from .stream_entity_audit_v1 import read_json_lines,run,write_query_groups


PAWN_FIELDS=('m_hController','m_hActiveWeapon','m_iHealth','m_lifeState','m_fFlags',
             'm_bIsScoped','m_bIsLookingAtWeapon','m_bIsHoldingLookAtWeapon')
CONTROLLER_FIELDS=('m_hPlayerPawn','m_steamID','m_iszPlayerName','m_iTeamNum')
WEAPON_FIELDS=('m_hOuter','m_hOwnerEntity','m_hParent','m_nSubclassID','m_iItemDefinitionIndex',
    'm_hModel','m_iClip1','m_iClip2','m_pReserveAmmo','m_bInReload','m_bReloadVisuallyComplete',
    'm_hSequence','m_flSeqStartTime','m_flSeqFixedCycle','m_flPlaybackRate',
    'm_flFireSequenceStartTime','m_nFireSequenceStartTimeChange','m_fLastShotTime',
    'm_ePlayerFireEventAttackType','m_nNextPrimaryAttackTick','m_flNextPrimaryAttackTickRatio',
    'm_nNextSecondaryAttackTick','m_flNextSecondaryAttackTickRatio','m_weaponMode',
    'm_zoomLevel','m_bBurstMode','m_bSilencerOn','m_flTimeSilencerSwitchComplete',
    'm_bPinPulled','m_fThrowTime','m_flThrowStrength','m_bJumpThrow','m_bRedraw',
    'm_bIsHeldByPlayer','m_bStartedArming','m_fArmedTime')


def scalar(value):
    if value.startswith(('U32(','I32(','U64(')) and value.endswith(')'):return int(value[4:-1])
    if value.startswith('F32(') and value.endswith(')'):
        number=float(value[4:-1])
        io.require(math.isfinite(number),'Non-finite source action scalar')
        return number
    if value in ('Bool(true)','Bool(false)'):return value=='Bool(true)'
    if value.startswith('String(') and value.endswith(')'):return json.loads(value[7:-1])
    raise ValueError('Unqualified scalar source field: '+value)


def lifecycle_at(events,entity,tick):
    current=None
    for event in events:
        if event['entity']!=entity or event['tick']>tick:continue
        if event['kind']=='create':current=event
        elif event['kind']=='delete':current=None
        else:raise ValueError('Unknown source entity lifetime operation')
    return current


def event_projection(raw):
    if type(raw) is not int or not -(1<<31)<=raw<=0xffffffff:
        raise ValueError('Explicit 32-bit event pawn operand required')
    unsigned=raw&0xffffffff
    if unsigned==0xffffffff:raise ValueError('Null source event pawn operand')
    # This is a projection check, not full handle authority. The audited
    # controller->pawn and pawn->controller links supply the actual wire14.
    return dict(raw_u32=unsigned,index15=unsigned&32767,serial_low10=unsigned>>15&1023,
                retained_bit14=bool(unsigned&16384),raw_event_is_full_wire_authority=False)


def class_matches_token(class_name,token):
    if not isinstance(token,str) or not token.startswith('weapon_'):return False
    name=token[7:].replace('_','').lower()
    if class_name=='CKnife':return name.startswith('knife') or name=='bayonet'
    cls=class_name.removeprefix('CWeapon').removeprefix('C').replace('_','').lower()
    return cls==name


def predecessor_packet(packets,tick):
    index=bisect.bisect_left(packets,tick)
    io.require(index<len(packets) and packets[index]==tick,'Action must have an actual source packet')
    return packets[index-1] if index else None


def hold_intervals(observations,last_tick):
    """Checkpoint observations seed state; they never imply a new draw."""
    by_pawn=collections.defaultdict(dict)
    for row in observations:
        key=(row['pawn'],row['tick']);prior=by_pawn[key[0]].get(key[1])
        if prior is None or row['restore_point']:
            by_pawn[key[0]][key[1]]=row
        elif not prior['restore_point']:
            io.require(prior['handle']==row['handle'],'Conflicting ordinary source hold observations')
    result=[]
    for pawn,points in sorted(by_pawn.items()):
        current=None
        for tick,row in sorted(points.items()):
            io.require(0<tick<=last_tick,'Hold observation outside the positive source timeline')
            if current is not None and current['handle']==row['handle'] and current['pawn_wire']==row['pawn_wire']:
                current['observations'].append(row)
                continue
            if current is not None:
                current['end']=tick-1;result.append(current)
            kind=('opening_state' if current is None else 'new_pawn_generation'
                  if current['pawn_wire']!=row['pawn_wire'] else 'checkpoint_state'
                  if row['restore_point'] else 'active_change')
            current=dict(pawn=pawn,pawn_wire=row['pawn_wire'],start=tick,end=last_tick,handle=row['handle'],
                begin_kind=kind,draw_intent_observed=kind=='active_change' and row['handle']!=0xffffff,
                observations=[row])
        if current is not None:result.append(current)
    return result


def actual_clocks(path):
    clocks={};origin=None;checkpoints=[]
    with Path(path).open('rb') as stream,mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        for ordinal,frame in enumerate(wire.frames(data)):
            kind=frame[1]&~64
            if kind==1:
                header={n:v for n,_,v,_ in wire.fields(payload(frame))}
                io.require((header.get(2),header.get(5),header.get(13))==(14055,b'de_nuke',10231),
                           'This legacy action route requires the tested 14055/10231 Nuke family')
                origin=header[15]
            if kind not in (7,13):continue
            packet=one_field(payload(frame),2) if kind==13 else payload(frame)
            ticks=[v for m,body,_,_ in wire.messages(one_field(packet,3)) if m==4
                   for n,wt,v,_ in wire.fields(body) if n==1 and wt==0]
            io.require(len(ticks)==1,'One actual recorded NET tick per packet required')
            if frame[2]>0:
                io.require(origin is not None and ticks[0]==origin+frame[2],
                           'Legacy source packet clock does not follow its recorded origin')
                clocks[frame[2]]=dict(server_tick=ticks[0],frame_ordinal=ordinal,checkpoint=kind==13)
            if kind==13:checkpoints.append(frame[2])
    return origin,clocks,checkpoints


def path_map(rows,names):
    result={}
    for name in names:
        paths={tuple(row['field_path']) for row in rows if row['field_name'].endswith('.'+name)}
        if name=='m_pReserveAmmo' and paths:
            prefix=next(iter(paths))[:-1]
            io.require(len(paths)<=64 and all(p[:-1]==prefix for p in paths)
                       and {p[-1] for p in paths}==set(range(len(paths))),
                       'Contiguous source reserve-ammo array required')
            result.update({f'{name}[{p[-1]}]':list(p) for p in sorted(paths)})
            continue
        io.require(len(paths)<=1,'Ambiguous source field path: '+name)
        if paths:result[name]=list(next(iter(paths)))
    return result


def serializer_paths(reader,demo,class_name,names):
    """Resolve paths from the source class even when its first instance omits their values."""
    raw=subprocess.check_output([str(reader),'class-paths',str(demo),'--class',class_name],timeout=90)
    io.require(0<len(raw)<=2*1024**2,'Bounded source serializer required')
    rows=[]
    for line in raw.decode('utf-8').splitlines():
        name,path=line.split('\t',1)
        rows.append(dict(field_name=name,field_path=json.loads(path)))
    return path_map(rows,names)


def values_by_point(rows,paths):
    names={tuple(path):name for name,path in paths.items()};result=collections.defaultdict(dict)
    for row in rows:
        if row['value']=='<absent/default>':continue
        key=(row['tick'],row['entity_id'],row['serial'])
        name=names.get(tuple(row['field_path']))
        if name is not None:result[key][name]=scalar(row['value'])
    return result


def audit_query_batches(queries, *, field_budget=48000):
    """Shard exact resident queries by expected output size while retaining input order."""
    batch=[];fields=0
    for query in queries:
        # An all-fields query returns a whole resident entity, including nested vectors.
        size=len(query['field_paths']) or 1024
        if batch and fields+size>field_budget:
            yield batch
            batch=[];fields=0
        batch.append(query);fields+=size
    if batch:yield batch


def action_operands(event,current,previous,matches):
    """Admit an owned exact-generation operand, including a grenade's last held snapshot."""
    choices=[]
    for phase,item in (('completed_event_packet',current),('predecessor_packet',previous)):
        if not item or not item['ownership_verified']:
            continue
        if event['name']=='weapon_fire':
            if not matches(item,event['keys']['weapon']):continue
        elif phase!='completed_event_packet':
            continue
        if choices and choices[0][1]['handle']==item['handle']:
            continue
        choices.append((phase,item))
    return choices


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--candidate',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--resident-auditor',type=Path)
    parser.add_argument('--resident-auditor-sha256')
    parser.add_argument('--schema-reader',type=Path)
    parser.add_argument('--schema-reader-sha256')
    args=parser.parse_args(argv);fresh_directory(args.out)
    extra_tools={}
    for name in ('resident_auditor','schema_reader'):
        path,digest=getattr(args,name),getattr(args,name+'_sha256')
        io.require(bool(path)==bool(digest),'Source tool path and digest must be supplied together')
        if path:
            ref=io.pin(path);io.require(ref['sha256']==digest.upper(),'Source tool changed: '+name)
            extra_tools[name]=ref
    source=pin_demo(args.source);classes,packets=class_and_packet_index(args.source)
    origin,clocks,checkpoints=actual_clocks(args.source);interval=interval_from_source(args.source)
    tools=Toolset();args.out.mkdir()
    def audit(queries,name,demo=args.source):
        if args.resident_auditor:
            query=args.out/(name+'-query.jsonl')
            with query.open('x',encoding='utf-8') as stream:
                write_query_groups(stream,sorted(queries,key=lambda row:row['tick']))
            return list(run([str(args.resident_auditor),str(demo),str(query)],args.out/'resident-audit.log',
                            timeout=180,decode=read_json_lines))
        query=args.out/(name+'-query.json');io.require(not query.exists(),'Fresh source query required')
        rows=[]
        for batch in audit_query_batches(queries):
            query.write_text(json.dumps(dict(queries=batch)))
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(query)],timeout=180)
            io.require(len(raw)<=32*1024**2,'Bounded resident source export required')
            rows.extend(json.loads(raw))
        return rows
    def request(tick,generation,paths=()):
        return dict(tick=tick,entity_id=generation['entity'],serial=generation['serial'],
                    class_id=generation['class_id'],field_paths=list(paths))
    raw=subprocess.check_output([str(tools.tool('inspect-entity-events')),str(args.source)],timeout=180)
    io.require(len(raw)<=32*1024**2,'Bounded source lifecycle required');life=json.loads(raw)
    life_by_entity=collections.defaultdict(list)
    for event in life:life_by_entity[event['entity']].append(event)
    def generation_at(entity,tick):
        return lifecycle_at(life_by_entity.get(entity,()),entity,tick)
    first=packets[0]
    controllers={row['entity']:row for row in life if row['class_name']=='CCSPlayerController'
                 and row['kind']=='create' and row['tick']<=first}
    controller_rows=audit([request(first,g) for g in controllers.values()],'controller-discovery')
    controller_paths=path_map(controller_rows,CONTROLLER_FIELDS)
    io.require(set(controller_paths)==set(CONTROLLER_FIELDS),'Original controller identity fields required')
    cv=values_by_point(controller_rows,controller_paths);roster=[]
    for (_,entity,serial),state in cv.items():
        if not state['m_steamID'] or state['m_hPlayerPawn']==0xffffff:continue
        handle=state['m_hPlayerPawn'];pawn=generation_at(handle&16383,first)
        io.require(pawn and pawn['serial']==handle>>14 and pawn['class_name']=='CCSPlayerPawn',
                   'Controller opening pawn generation differs')
        roster.append(dict(controller=entity,controller_serial=serial,player=state['m_iszPlayerName'],
            steam_id=str(state['m_steamID']),pawn=pawn['entity'],pawn_wire=handle,team=state['m_iTeamNum']))
    io.require(len(roster)==10 and len({r['pawn_wire'] for r in roster})==10,'Ten exact opening player generations required')
    pawn_discovery=audit([request(first,generation_at(roster[0]['pawn'],first))],'pawn-discovery')
    pawn_paths=path_map(pawn_discovery,PAWN_FIELDS)
    io.require(set(PAWN_FIELDS)<=set(pawn_paths),'Required original pawn state fields absent')
    events=[e for e in source_weapon_events.read_events(args.source)
            if e['name'] in ('weapon_fire','weapon_reload','weapon_zoom') and e['tick']>=first]
    io.require(events,'Original weapon action events required')
    controller_queries={};bound=[]
    for event in events:
        controller=generation_at(event['keys']['userid']+1,event['tick'])
        io.require(controller and controller['class_name']=='CCSPlayerController','Source event controller not resident')
        key=(event['tick'],controller['entity'],controller['serial'])
        controller_queries[key]=request(event['tick'],controller,controller_paths.values())
        bound.append(dict(event=event,controller=controller,controller_key=key))
    controller_state=values_by_point(audit(list(controller_queries.values()),'action-controllers'),controller_paths)
    pawn_queries={}
    for row in bound:
        event=row['event'];controller=row['controller'];handle=controller_state[row['controller_key']]['m_hPlayerPawn']
        projection=event_projection(event['keys']['userid_pawn'])
        io.require((projection['index15'],projection['serial_low10'])==(handle&16383,handle>>14),
                   'Source event projection and authoritative controller pawn disagree')
        pawn=generation_at(handle&16383,event['tick'])
        io.require(pawn and pawn['serial']==handle>>14 and pawn['class_name']=='CCSPlayerPawn','Source pawn generation differs')
        previous=predecessor_packet(packets,event['tick'])
        row.update(pawn=pawn,pawn_wire=handle,event_projection=projection,previous_tick=previous)
        for tick in (event['tick'],previous):
            if tick is None:continue
            g=generation_at(pawn['entity'],tick)
            if g and g['serial']==pawn['serial']:
                pawn_queries[tick,g['entity'],g['serial']]=request(tick,g,pawn_paths.values())
    for actor in roster:
        g=generation_at(actor['pawn'],first);pawn_queries[first,g['entity'],g['serial']]=request(first,g,pawn_paths.values())
        for tick in checkpoints:
            if tick<=0:continue
            g=generation_at(actor['pawn'],tick)
            io.require(g and g['serial']==actor['pawn_wire']>>14,'Checkpoint pawn generation differs from opening roster')
            pawn_queries[tick,g['entity'],g['serial']]=request(tick,g,pawn_paths.values())
    ps=values_by_point(audit(list(pawn_queries.values()),'action-pawns'),pawn_paths)
    weapon_queries={};operands={};unresolved=[]
    def operand(tick,pawn,pawn_wire):
        if tick is None:return None
        state=ps.get((tick,pawn['entity'],pawn['serial']))
        if state is None:return None
        active=state['m_hActiveWeapon']
        if active==0xffffff:return None
        g=generation_at(active&16383,tick)
        if not g or g['serial']!=active>>14:return None
        key=(tick,g['entity'],g['serial'])
        io.require(key not in operands or operands[key]['pawn_wire']==pawn_wire,
                   'Two source pawns claim the same active weapon generation in one snapshot')
        operands[key]=dict(generation=g,pawn_wire=pawn_wire,handle=active)
        weapon_queries[key]=request(tick,g)
        return key
    for row in bound:
        event=row['event'];pawn=row['pawn'];state=ps[event['tick'],pawn['entity'],pawn['serial']]
        io.require(state['m_hController']==row['controller']['entity']|(row['controller']['serial']<<14),
                   'Source pawn/controller reverse link differs')
        row['current_operand']=operand(event['tick'],pawn,row['pawn_wire'])
        row['previous_operand']=operand(row['previous_tick'],pawn,row['pawn_wire'])
    opening=[]
    for actor in roster:
        pawn=generation_at(actor['pawn'],first);key=operand(first,pawn,actor['pawn_wire'])
        opening.append(dict(actor=actor,operand=key,pawn_state=ps[first,pawn['entity'],pawn['serial']]))
    # Discover only once per class; all later snapshots request selected fields.
    discovery={}
    for key,op in operands.items():discovery.setdefault(op['generation']['class_id'],weapon_queries[key])
    if args.schema_reader:
        class_names={cls:name for name,cls in classes.items()}
        weapon_paths={cls:serializer_paths(args.schema_reader,args.source,class_names[cls],WEAPON_FIELDS)
                      for cls in discovery}
        required={'m_hOuter','m_hOwnerEntity','m_hParent','m_iItemDefinitionIndex','m_nSubclassID'}
        io.require(all(required<=set(paths) for paths in weapon_paths.values()),
                   'Source weapon ownership and identity serializer fields are absent')
    else:
        wr=audit(list(discovery.values()),'weapon-discovery')
        by_class=collections.defaultdict(list)
        for row in wr:by_class[row['class_id']].append(row)
        weapon_paths={cls:path_map(rows,WEAPON_FIELDS) for cls,rows in by_class.items()}
    selected_queries=[]
    for key,op in operands.items():
        selected_queries.append(request(key[0],op['generation'],weapon_paths[op['generation']['class_id']].values()))
    wr=audit(selected_queries,'action-weapons');weapon_state={}
    for cls,paths in weapon_paths.items():
        weapon_state.update(values_by_point([r for r in wr if r['class_id']==cls],paths))
    def witness(key):
        if key is None:return None
        op=operands[key];state=weapon_state.get(key,{})
        owner=state.get('m_hOwnerEntity');parent=state.get('m_hParent')
        io.require(state.get('m_hOuter',op['handle'])==op['handle'],'Source weapon self handle differs')
        return dict(tick=key[0],handle=op['handle'],generation=op['generation'],fields=state,
                    ownership_verified=op['pawn_wire'] in (owner,parent),full_generation_verified=True)
    # Engine class spelling is not an item-name table (e.g. incendiary versus
    # incgrenade). Resolve exceptional spellings through actual item IDs and
    # the installed inherited item schema instead of adding class aliases.
    fallback_items=set()
    for row in bound:
        event=row['event']
        if event['name']!='weapon_fire':continue
        for key in (row['current_operand'],row['previous_operand']):
            if key is None:continue
            op=operands[key];item=weapon_state[key].get('m_iItemDefinitionIndex')
            if item and not class_matches_token(op['generation']['class_name'],event['keys']['weapon']):
                fallback_items.add(item)
    item_evidence=item_models(sorted(fallback_items)) if fallback_items else None
    item_names={r['item_def_index']:r['name'] for r in item_evidence['items']} if item_evidence else {}
    def matches(item,token):
        return (class_matches_token(item['generation']['class_name'],token)
                or item_names.get(item['fields'].get('m_iItemDefinitionIndex'))==token)
    actions=[]
    for row in bound:
        event=row['event'];current=witness(row['current_operand']);previous=witness(row['previous_operand'])
        choices=action_operands(event,current,previous,matches)
        if len(choices)!=1:
            unresolved.append(dict(event=event,reason='No unique owned action operand across the source packet boundary',current=current,previous=previous));continue
        phase,weapon=choices[0]
        actions.append(dict(kind=event['name'],tick=event['tick'],event=event,
            pawn_wire=row['pawn_wire'],pawn_generation=row['pawn'],controller_generation=row['controller'],
            event_projection=row['event_projection'],pawn_state=ps[event['tick'],row['pawn']['entity'],row['pawn']['serial']],
            weapon=weapon,operand_observation=phase,recorded_server_tick=clocks[event['tick']]['server_tick'],
            observation_is_native_command_phase=False))
    for row in opening:
        row['weapon']=witness(row.pop('operand'))
        if row['weapon']:
            fields=row['weapon']['fields'];now=clocks[first]['server_tick']*interval
            row['source_weapon_age_evidence']=dict(recorded_time=now,
                since_last_shot=now-fields['m_fLastShotTime'] if 'm_fLastShotTime' in fields else None,
                since_sequence_start=now-fields['m_flSeqStartTime'] if 'm_flSeqStartTime' in fields else None,
                initial_animation_intent_qualified=False)
    candidate=None
    if args.candidate:
        candidate=pin_demo(args.candidate);target_classes,_=class_and_packet_index(args.candidate)
        modern=('m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTimestamp',
                'm_nDeployTick','m_flWeaponActionPlaybackRate','m_bIsInStealthReload')
        generations={}
        for row in opening:
            if row['weapon']:
                source_generation=row['weapon']['generation'];name=source_generation['class_name']
                io.require(name in target_classes,'Candidate dropped an opening source weapon class')
                generations[row['weapon']['handle']]=dict(source_generation,class_id=target_classes[name])
        discovery={g['class_id']:request(first,g) for g in generations.values()}
        target_rows=audit(list(discovery.values()),'candidate-weapon-discovery',args.candidate)
        maps={cls:path_map([r for r in target_rows if r['class_id']==cls],modern) for cls in discovery}
        io.require(all({'m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTimestamp','m_nDeployTick'}
                       <=set(paths) for paths in maps.values()),'Candidate opening gameplay fields are absent')
        target_rows=audit([request(first,g,maps[g['class_id']].values()) for g in generations.values()],
                          'candidate-opening-states',args.candidate)
        states={}
        for cls,paths in maps.items():
            states.update(values_by_point([r for r in target_rows if r['class_id']==cls],paths))
        for row in opening:
            if not row['weapon']:continue
            generation=row['weapon']['generation'];state=states[first,generation['entity'],generation['serial']]
            row['candidate_weapon_state']=state
            row['candidate_origin_deploy_seed']=(state.get('m_iWeaponGameplayAnimState')==11
                and state.get('m_nDeployTick')==clocks[first]['server_tick'])
        io.require(pin_demo(args.candidate)==candidate,'Candidate changed during legacy extraction')
    timeline=args.out/'weapon-timeline.csv'
    subprocess.run([str(tools.tool('demo-writer')),'weapon-timeline',str(args.source),'--output',str(timeline)],
                   check=True,capture_output=True,timeout=180)
    with timeline.open() as stream:changes=list(csv.DictReader(stream))
    seed=min([first]+[t for t in checkpoints if 0<t<=first])
    observations=[]
    for row in changes:
        tick=int(row['tick']);pawn=int(row['pawn_entity']);handle=int(row['handle'])
        if tick<seed:continue
        generation=generation_at(pawn,tick)
        io.require(generation and generation['class_name']=='CCSPlayerPawn','Timeline source pawn lifetime missing')
        observations.append(dict(tick=tick,pawn=pawn,pawn_wire=pawn|(generation['serial']<<14),handle=handle,restore_point=False,
            origin='source_weapon_timeline',weapon_class=row['weapon_class'],subclass_id=row['subclass_id']))
    restores=[]
    for tick in sorted(set([seed]+[t for t in checkpoints if t>0])):
        for actor in roster:
            state=ps[tick,actor['pawn'],actor['pawn_wire']>>14]
            observation=dict(tick=tick,pawn=actor['pawn'],pawn_wire=actor['pawn_wire'],handle=state['m_hActiveWeapon'],restore_point=True,
                origin='audited_completed_checkpoint' if tick in checkpoints else 'audited_opening',
                health=state['m_iHealth'],life_state=state['m_lifeState'])
            observations.append(observation);restores.append(observation)
    holds=hold_intervals(observations,packets[-1])
    unresolved_holds=[]
    for hold in holds:
        handle=hold['handle']
        if handle==0xffffff:
            hold['weapon_generation']=None;continue
        generation=generation_at(handle&16383,hold['start'])
        if not generation or generation['serial']!=handle>>14:
            unresolved_holds.append(dict(pawn=hold['pawn'],start=hold['start'],handle=handle,
                                         reason='Source active handle has no matching resident generation'))
            hold['weapon_generation']=None
        else:hold['weapon_generation']=generation
    for action in actions:
        if action['operand_observation']!='completed_event_packet':continue
        matches=[h for h in holds if h['pawn']==action['pawn_generation']['entity']
                 and h['start']<=action['tick']<=h['end']]
        io.require(len(matches)==1 and matches[0]['handle']==action['weapon']['handle'],
                   'Reconciled source hold timeline disagrees with an audited action operand')
    tools.check_unchanged()
    for ref in extra_tools.values():io.require(io.pin(ref['path'])==ref,'Source tool changed during extraction')
    source_only=dict(schema='legacy-source-action-intents.v1',producer=io.pin(__file__),source=source,
        toolset=tools.receipt(),origin=origin,interval=interval,first_observed_packet=first,last_packet=packets[-1],
        checkpoints=checkpoints,roster=roster,opening=opening,actions=actions,unresolved_actions=unresolved,
        candidate=candidate,item_token_resolution=item_evidence,
        action_event_count=len(events),bound_action_count=len(actions),timeline=io.pin(timeline),
        timeline_rows=changes,source_field_paths=dict(controller=controller_paths,pawn=pawn_paths,
            weapons={str(cls):paths for cls,paths in weapon_paths.items()}),
        hold_intervals=holds,checkpoint_active_observations=restores,
        unresolved_hold_generations=unresolved_holds,
        source_unchanged=pin_demo(args.source)==source,full_raw_field_exports_retained=False,
        candidate_unchanged=not args.candidate or pin_demo(args.candidate)==candidate,
        legacy_opening_animation_qualified=False,native_execution=False,conversion_qualified=False,promoted=False)
    if extra_tools:source_only['extra_tools']=extra_tools
    (args.out/'intents.json').write_text(json.dumps(source_only,indent=2)+'\n')
    print(json.dumps(dict(events=len(events),bound=len(actions),unresolved=len(unresolved),
                         holds=len(holds),unresolved_hold_generations=len(unresolved_holds),
                         roster=len(roster),source_unchanged=source_only['source_unchanged'])))


if __name__=='__main__':main()

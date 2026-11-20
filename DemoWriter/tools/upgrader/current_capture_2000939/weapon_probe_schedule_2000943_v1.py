"""Validate source-derived held windows and compare exact native identities."""
import re
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..demo_file_io_v1 import pin_demo


def source_plan_roster(plan):
    io.require(plan['schema']=='source-derived-native-weapon-probe-windows.v1' and
               plan.get('selection')=='all_source_points','Source-wide probe plan required')
    maximum=plan['source_last_packet_label']
    io.require(type(maximum) is int and 2<=maximum<1_000_000,'Bounded source packet extent required')
    rows=plan['roster'];io.require(isinstance(rows,list) and len(rows)==10,'Ten source roster entries required')
    actors={}
    for row in rows:
        pawn,handle=row['pawn'],row['pawn_wire_handle']
        io.require(type(pawn) is int and 0<pawn<0x3fff and type(handle) is int and
                   0<handle<1<<31 and handle&0x3fff==pawn and pawn not in actors,
                   'Exact unique source pawn generation required')
        io.require(re.fullmatch(r'[A-Za-z0-9_. -]{1,64}',row['player']), 'Bounded source player name required')
        actors[pawn]=handle
    io.require(sorted(actors)==plan['planned_pawns'] and plan['planned_match_thirds']==[0,1,2],
               'Source probe roster or temporal coverage differs')
    return actors,maximum


def select_points(plan,demo,roster,maximum_tick=6500):
    io.require(plan['schema']=='source-derived-native-weapon-probe-windows.v1' and plan['candidate']==demo,
               'Weapon probe plan candidate differs')
    io.require(pin_demo(plan['source']['path'])==plan['source'] and io.pin(plan['timeline']['path'])==plan['timeline'],
               'Weapon probe source/timeline changed')
    io.require(type(maximum_tick) is int and 2<=maximum_tick<1_000_000,'Bounded source packet extent required')
    points=plan['points'];io.require(1<=len(points)<=192,'Bounded weapon probe plan required')
    if 'subclass_trial' in plan:
        trial_ref,trial=io.document(plan['subclass_trial']['path'])
        parent_ref,parent=io.document(trial['input_plan']['path'])
        io.require(trial['schema']=='single-awp-subclass-trial.2000947.v1'
                   and trial_ref==plan['subclass_trial'] and parent_ref==trial['input_plan']
                   and trial['parent']==parent['candidate'] and trial['candidate']==demo
                   and trial['probe'] in parent['points'] and trial['ordinary_creates']==1
                   and trial['probe']['weapon_class']=='CWeaponAWP'
                   and trial['probe']['handle']==trial['handle']
                   and trial['probe']['subclass']==trial['source_subclass']
                   and type(trial['candidate_subclass']) is int and 0<trial['candidate_subclass']<=0xffffffff
                   and trial['candidate_subclass']!=trial['source_subclass']
                   and trial['checkpoint_creates']>0
                   and len(trial['exact_scalar_replacements'])==1+trial['checkpoint_creates'],
                   'Exact single-lifetime subclass trial receipt required')
        expected=[dict(point,candidate_subclass=trial['candidate_subclass'])
                  if point['handle']==trial['handle'] else point for point in parent['points']]
        io.require(plan==dict(parent,candidate=demo,points=expected,subclass_trial=trial_ref),
                   'Only the witnessed candidate subclass may differ from its source plan')
    else:
        io.require(all('candidate_subclass' not in p for p in points),
                   'Candidate subclass overrides require a verified trial')
    selected={}
    for row in points:
        io.require(type(row['pawn']) is int and row['pawn'] in roster and
                   row['pawn_wire_handle']==roster[row['pawn']],'Probe source pawn generation differs')
        io.require(type(row['tick']) is int and 2<=row['tick']<=maximum_tick and
                   row['start']<=row['tick']<=row['end'],'Probe label is outside the held interval')
        io.require(re.fullmatch(r'[A-Za-z0-9_. -]{1,64}',row['player']) and
                   re.fullmatch(r'C[A-Za-z0-9_]{1,63}',row['weapon_class']),'Bounded probe player/class required')
        io.require(type(row['handle']) is int and 0<row['handle']<0xfffffffe and
                   type(row['subclass']) is int and 0<=row['subclass']<=0xffffffff,'Exact active handle/subclass required')
        state=row['source_snapshot']
        io.require(state==row['candidate_snapshot'] and 0<state['m_iHealth']<=100 and
                   state['m_hActiveWeapon']==row['handle'],'Equal living source/candidate held state required')
        selected.setdefault((row['weapon_class'],row['subclass']),row)
    io.require(len(selected)==plan['covered_groups']==plan['source_class_subclass_groups'] and
               not plan['unplanned_groups'],'Probe plan does not cover all declared source groups')
    if plan.get('selection')=='all_source_points':
        io.require(len({(p['tick'],p['pawn'],p['handle']) for p in points})==len(points),'Duplicate source probe point')
        io.require({p['pawn'] for p in points}==set(roster),'Source probe schedule omits a roster pawn')
        return points
    return list(selected.values())


def require_probe_actor(point,actor):
    io.require(actor['index']==point['pawn'] and actor['source_wire_handle']==point['pawn_wire_handle'] and
               actor['active_weapon_wire_handle']==point['handle'] and
               actor['health']==point['source_snapshot']['m_iHealth'],'Native held state differs from source probe')
    identity=actor['native_weapon_identity']
    io.require(identity['two_pass_equal'] and identity['weapon_full_handle']==actor['active_weapon_full_handle'] and
               identity['values']['m_nSubclassID']==point.get('candidate_subclass',point['subclass']),
               'Native active weapon subclass differs from source probe')
    io.require(actor['pawn']['model_name'].startswith('agents/models/') and
               actor['weapon']['model_name'].startswith('weapons/models/') and
               'error' not in actor['weapon']['model_name'].lower(),'Native pawn/weapon resource is unexpected')


def filter_classes(points,names):
    io.require(names and len(names)==len(set(names)) and set(names)<=set(p['weapon_class'] for p in points),
               'Unique source weapon classes required for a probe subset')
    return [p for p in points if p['weapon_class'] in names]


def filter_ticks(points, ticks):
    io.require(ticks and len(ticks) == len(set(ticks)), 'Unique source probe ticks required')
    selected = []
    for tick in ticks:
        matches = [point for point in points if point['tick'] == tick]
        io.require(len(matches) == 1, 'One unambiguous source probe required at tick '+str(tick))
        selected.append(matches[0])
    return selected

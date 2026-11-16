"""Validate source-derived held windows and compare exact native identities."""
import re
from ..current_capture_2000938 import destination_dockcase_v1 as io


def select_points(plan,demo,roster):
    io.require(plan['schema']=='source-derived-native-weapon-probe-windows.v1' and plan['candidate']==demo,
               'Weapon probe plan candidate differs')
    io.require(io.pin(plan['source']['path'])==plan['source'] and io.pin(plan['timeline']['path'])==plan['timeline'],
               'Weapon probe source/timeline changed')
    points=plan['points'];io.require(1<=len(points)<=192,'Bounded weapon probe plan required')
    selected={}
    for row in points:
        io.require(type(row['pawn']) is int and row['pawn'] in roster and
                   row['pawn_wire_handle']==roster[row['pawn']],'Probe source pawn generation differs')
        io.require(type(row['tick']) is int and 2<=row['tick']<=6500 and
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
    return list(selected.values())


def require_probe_actor(point,actor):
    io.require(actor['index']==point['pawn'] and actor['source_wire_handle']==point['pawn_wire_handle'] and
               actor['active_weapon_wire_handle']==point['handle'] and
               actor['health']==point['source_snapshot']['m_iHealth'],'Native held state differs from source probe')
    identity=actor['native_weapon_identity']
    io.require(identity['two_pass_equal'] and identity['weapon_full_handle']==actor['active_weapon_full_handle'] and
               identity['values']['m_nSubclassID']==point['subclass'],
               'Native active weapon subclass differs from source probe')
    io.require(actor['pawn']['model_name'].startswith('agents/models/') and
               actor['weapon']['model_name'].startswith('weapons/models/') and
               'error' not in actor['weapon']['model_name'].lower(),'Native pawn/weapon resource is unexpected')


def filter_classes(points,names):
    io.require(names and len(names)==len(set(names)) and set(names)<=set(p['weapon_class'] for p in points),
               'Unique source weapon classes required for a probe subset')
    return [p for p in points if p['weapon_class'] in names]

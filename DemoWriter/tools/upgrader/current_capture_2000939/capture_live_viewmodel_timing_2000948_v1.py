"""Compare a paused weapon-service timing vector with the recorded packet."""

import argparse
from functools import partial
from pathlib import Path
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..network_anim_timing_v1 import decode
from ..numeric_report_io_v1 import document
from ..readonly_scene_metadata_v1 import number, pointer, read as memory, string
from .capture_prerolled_viewmodel_2000948_v1 import camera_checked_viewmodel
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_hud_pose_2000948_v1 import hud_pose_links
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity
from .readonly_weapon_state_2000943_v1 import weapon_state


FIELDS = {
    'C_BasePlayerPawn': 'm_pWeaponServices',
    'CCSPlayer_WeaponServices': 'm_networkAnimTiming',
}


def checked_offsets(observer, profile):
    io.require(profile['schema'] == 'native-viewmodel-wire-schema.2000948.v1' and
               profile['client']['sha256'] == observer.modules['client.dll']['sha256'] == CLIENT_SHA,
               'Current loaded weapon-service schema required')
    offsets = {}
    for name, field_name in FIELDS.items():
        cls = profile['classes'][name]
        record = observer.client + int(cls['class_record_rva'],16)
        io.require(string(observer,pointer(observer,record+8,1)) == name and
                   number(observer,record+32,'I') == cls['size'] and
                   number(observer,record+36,'H') == cls['field_count'], 'Loaded schema class differs')
        fields = pointer(observer,record+48)
        [field] = cls['fields']
        slot = observer.client + int(field['field_record_rva'],16)
        io.require(fields <= slot < fields+32*cls['field_count'] and (slot-fields)%32 == 0 and
                   string(observer,pointer(observer,slot,1)) == field['name'] == field_name and
                   number(observer,slot+16,'I') == field['offset'] <= cls['size']-16,
                   'Loaded schema field name, offset or extent differs')
        offsets[field_name] = field['offset']
    return offsets


def snapshot(observer, point, profile):
    offsets = checked_offsets(observer,profile)
    pawn = point['pawn']
    wire = point['pawn_wire_handle']
    before = observer.bound_actor(pawn,wire)
    io.require(before['active_weapon_wire_handle'] == point['handle'],'Exact source-held generation required')
    tick = point['tick']
    start = observer.demo_clock()['normalized_tick_readonly_candidate']
    io.require(start == tick,'Exact native playhead required before timing read')

    def read_vector():
        service = pointer(observer,before['pawn_entity'] + offsets['m_pWeaponServices'])
        vtable = pointer(observer,service)
        io.require(observer.client <= vtable < observer.client + observer.modules['client.dll']['image_size'],
                   'Live weapon service vtable lies outside the checked client')
        raw = memory(observer,service + offsets['m_networkAnimTiming'],16)
        count, _, address = struct.unpack('<IIQ',raw)
        io.require(count <= 1024,'Bounded live weapon-timing vector required')
        data = memory(observer,address,count) if count else b''
        return service,raw,data

    first = read_vector()
    second = read_vector()
    after = observer.bound_actor(pawn,wire)
    end = observer.demo_clock()['normalized_tick_readonly_candidate']
    io.require(first == second and before == after and end == tick,'Live weapon timing changed across paired reads')
    _,header,data = first
    tree = None
    error = None
    if data:
        try:
            tree = decode(data)
        except ValueError as refused:
            error = str(refused)
    return dict(tick=tick,count=len(data),hex=data.hex(),header_words=list(struct.unpack('<4I',header)[:2]),
                tree=tree,decode_error=error,loaded_schema_verified=True,
                two_pass_equal=True,active_handle=point['handle'])


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('plan','schema-profile','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--ticks',type=int,nargs='+',required=True)
    parser.add_argument('--preroll',type=int,choices=range(1,9),default=8)
    args = parser.parse_args()
    _,plan = document(args.plan)
    profile_ref,profile = document(args.schema_profile)
    points = {t:next(p for p in plan['points'] if p['tick']==t) for t in args.ticks}
    io.require(len(points)==len(args.ticks) and 0<len(points)<=12,'Distinct bounded live timing labels required')
    observer = None

    def reader(process):
        nonlocal observer
        observer = OwnedReader(process)
        return observer

    def probe(process,send,read,tick):
        before = snapshot(observer,points[tick],profile)
        render = camera_checked_viewmodel(process,send,read,tick)
        after = snapshot(observer,points[tick],profile)
        io.require(before == after and io.pin(args.schema_profile)==profile_ref,
                   'Timing or static schema changed while measuring the displayed layer')
        return dict(render,word_timing=before,timing_schema=profile_ref)

    here = Path(__file__).parent
    weapon_profile = here.parent/'profiles/weapon_native_state_2000948.json'
    task_readers = {'identity':weapon_identity,'hud':hud_pose_links,
                    'state':partial(weapon_state,profile_path=weapon_profile,schema='native-weapon-state-schema.2000948.v1')}
    deps = [here/name for name in ('capture_readonly_pose_step_2000946_v4.py','capture_prerolled_viewmodel_2000948_v1.py',
            'normal_step_preroll_2000946_v2.py','owned_window_pixels_v1.py','readonly_pose_2000948_v1.py',
            'readonly_weapon_identity_2000948_v1.py','readonly_weapon_state_2000943_v1.py',
            'readonly_hud_pose_2000948_v1.py','readonly_fixed_camera_lighting_2000948_v2.py',
            'readonly_viewmodel_window_2000948_v1.py','owned_frame_time_2000943_v1.py')]

    def step(send,read,observe,clock,*,start,target,mode,wire,rate):
        return advance_followed(send,read,observe,clock,start=start,target=target,mode=mode,wire=wire,rate=.0625)

    return capture([
        '--source-weapon-plan',str(args.plan),'--out',str(args.out),'--exact-seek','--opening-tick','0',
        '--fast','--paired-owner-inventory','--weapon-identity','--weapon-state','--hud-pose-links',
        '--observer-modes','2','--fps-limit','60','--seek-timescale','.01',
        '--observer-preroll-ticks',str(args.preroll),'--probe-ticks',*map(str,args.ticks)
    ],reader_class=reader,observer_validator=validate_observer_modes,capture_family='2000948',
        adapter_source=Path(__file__),adapter_dependencies=[*deps,weapon_profile,args.schema_profile],
        task_readers=task_readers,console_control=Control(1),exact_seek_waiter=wait_exact_seek,
        preroll_runner=step,paused_render_probe=probe)


if __name__ == '__main__':
    raise SystemExit(main())

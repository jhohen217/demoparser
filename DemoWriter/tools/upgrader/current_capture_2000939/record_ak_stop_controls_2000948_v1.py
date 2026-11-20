"""Record held-AK direction-stop and planted-stop controls on installed Nuke."""

import argparse
import math
from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from ..numeric_report_io_v1 import document
from ..score_grounded_fade_cohort_v1 import observed
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader


def source_targets(path, native_path):
    ref, motion = document(path)
    cohort_ref, cohort = document(motion['cohort']['path'])
    _, observations = observed(native_path,cohort['candidate'],cohort_ref)
    io.require(cohort_ref == motion['cohort'] and motion['original'] == cohort['original'],
               'Exact source position evidence required')
    targets = []
    for trajectory, first, cut, approach, name in zip(
            motion['cases'],(67080,114487),(67197,114566),(67195,114561),
            ('axis_stop','planted_stop'),strict=True):
        pawn = trajectory['pawn']
        rows = observations[pawn,first]['rows']
        by_tick = {x['tick']:x for x in trajectory['samples']}
        sample = rows[cut+1]
        incoming, contact = by_tick[approach],by_tick[cut]
        io.require(all(x['flags']&1 and x['weapon']==incoming['weapon'] for x in by_tick.values()) and
                   sample['pawn_model'] == 'agents/models/tm_phoenix/tm_phoenix.vmdl' and
                   sample['weapon_model'] == 'weapons/models/ak47/weapon_rif_ak47.vmdl',
                   'Grounded Phoenix AK source target required')
        targets.append(dict(kind=name,pawn=pawn,source_tick=cut,root=sample['pawn_root'],
                            model=sample['pawn_model'],bone_order_sha256=sample['bone_order_sha256'],
                            yaw=incoming['eye_yaw'],incoming=[64*x for x in incoming['position_delta'][:2]],
                            outgoing=[64*x for x in contact['position_delta'][:2]],
                            trajectory=trajectory['samples']))
    return ref,targets


def control(ref, targets, runway=None):
    ak, = weapon_controls(['ak47'])['weapons']

    def run(observer,send,read,report,save):
        owner = report['local_player']
        io.require(report['recording_kind']=='sourcetv' and observer.modules['client.dll']['sha256']==CLIENT_SHA,
                   'Exact current owned stock recorder required')
        cached = observer.actor_once(owner['pawn_index'],owner['pawn_wire_handle'])
        io.require(cached['weapon']['model_name']==ak['model'] and
                   all(cached['pawn']['model_name']==t['model'] and
                       cached['pawn']['bone_order_sha256']==t['bone_order_sha256'] for t in targets),
                   'Stock AK and body rig must match the source')
        cases = []
        report.update(ak_stop_source=ref,ak_stop_targets=targets,ak_stop_cases=cases,axis_runway=runway)

        def probe():
            pose = observer.fast_actor(cached)
            return dict(tick=pose['raw_clock']['tick_candidate'],root=pose['pawn']['scene_origin'],
                        handle=pose['active_weapon_wire_handle'])

        def sample_until(deadline, predicate):
            while time.monotonic() < deadline:
                try:
                    row = probe()
                except ValueError as error:
                    if str(error) != 'Fast pose/frame changed across paired reads':
                        raise
                else:
                    if predicate(row):
                        return row
                read(.004)
            return None

        for target in targets:
            x,y,z = target['root']
            yaw = target['yaw']
            moving_wall = target['kind']=='axis_stop'
            if moving_wall and runway:
                x,y,z = runway['root']
            direction = math.radians(yaw-((50 if runway else 45) if moving_wall else 90))
            keys = ('+forward','+right') if moving_wall else ('+right',)
            for index, distance in enumerate((72,79.5,86,93.5,100,108),1):
                x0,y0 = x-distance*math.cos(direction),y-distance*math.sin(direction)
                start = [x0,y0,z+2]
                case = dict(kind=target['kind'],case=index,start_requested=start,yaw=yaw,
                            keys=keys,counter_ticks=0 if moving_wall else index+3 if runway else (index-1)%3)
                cases.append(case)
                send('-forward','-left','-right')
                read(.6)
                send(f'setpos {x0:.6f} {y0:.6f} {z+2:.6f}',f'setang 0 {yaw:.6f} 0')
                read(.45)
                case['settled'] = sample_until(time.monotonic()+.5,
                                              lambda row: math.dist(row['root'][:2],start[:2])<2)
                if not case['settled']:
                    case['refusal']='Stock route did not settle at its requested start'
                    save()
                    continue
                send(f"echo CODEX_AK_STOP_{case['kind']}_{index}",*keys)
                try:
                    if moving_wall:
                        if runway:
                            first_tick = observer.clock()['tick_candidate']
                            moving_forward = True
                            deadline = time.monotonic()+1.25
                            while time.monotonic()<deadline:
                                t = observer.clock()['tick_candidate']-first_tick
                                if t>=76:
                                    break
                                on = t%8<7
                                if moving_forward!=on:
                                    send('+forward' if on else '-forward')
                                    moving_forward=on
                                read(.002)
                        else:
                            read(1.05)
                    else:
                        # Braking starts before the final source anchor. Record the input
                        # request and select the actual stopping sequence offline.
                        case['release'] = sample_until(time.monotonic()+1.4,lambda row: row['root'][1]>=y-16)
                        send('-right')
                        if not case['release']:
                            case['refusal']='Stock approach did not reach its release gate'
                        elif case['counter_ticks']:
                            tick = observer.clock()['tick_candidate']
                            case['counter_start'] = tick
                            send('+left')
                            stop = time.monotonic()+.18
                            while observer.clock()['tick_candidate'] < tick+case['counter_ticks'] and time.monotonic()<stop:
                                read(.002)
                            send('-left')
                        read(.45)
                finally:
                    send('-forward','-left','-right')
                case['finish_clock']=observer.clock()['tick_candidate']
                save()
        io.require(io.pin(ref['path'])==ref,'Source motion evidence changed')
        if runway:
            io.require(io.pin(runway['recording']['path'])==runway['recording'],'Verified runway input changed')
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('motion','native','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--axis-runway',type=Path,help='Use a verified nearby current-map axial stop and longer counter-strafe trials')
    args = parser.parse_args()
    ref, targets = source_targets(args.motion,args.native)
    runway = None
    if args.axis_runway:
        proof, prior = document(args.axis_runway)
        target = prior['awp_braking_target']
        io.require(prior['state']=='observations_collected' and prior['owned_process_closed'] and
                   prior['modules']['client.dll']['sha256']==CLIENT_SHA and prior['recording_kind']=='sourcetv' and
                   abs(target['post_velocity'][0]) < 1 and target['pre_velocity'][0] > 100,
                   'Owned current-build lateral stop route required')
        runway = dict(recording=proof,root=target['root'])
    return record(['--out',str(args.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,
                  capture_family='2000948',control_runner=control(ref,targets,runway),adapter_source=Path(__file__))


if __name__=='__main__':
    raise SystemExit(main())

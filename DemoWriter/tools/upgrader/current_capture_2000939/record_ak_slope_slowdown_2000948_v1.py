"""Record stock AK coast-to-walk trials on the source Nuke ramp."""

import argparse
import math
from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from ..numeric_report_io_v1 import document
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader


def source_target(source):
    ref, trace = document(source)
    cohort_ref, cohort = document(trace['cohort']['path'])
    io.require(trace['schema'] == 'source-ak-slope-slowdown.v1' and cohort_ref == trace['cohort'] and
               trace['source'] == cohort['original'], 'Exact source packet slowdown required')
    cut = trace['cut']
    rows = {r['tick']:r for r in trace['samples']}
    samples = [rows[t] for t in range(cut-8,cut+5)]
    io.require(all(r['flags']&1 and r['duck'] == 0 and r['held'] == rows[cut]['held'] for r in samples) and
               all(not r['walking'] for r in samples[:8]) and all(r['walking'] for r in samples[8:]),
               'Source must preserve grounded AK ownership through the walk edge')
    a,b = (rows[t]['origin'] for t in (cut-3,cut))
    dx,dy,dz = (y-x for x,y in zip(a,b,strict=True))
    io.require(dy < 0 and dz < 0, 'Descending source ramp required')
    return ref,dict(cut=cut,origin=b,view=rows[cut]['view'],
                    heading=math.degrees(math.atan2(dy,dx)),rise_per_y=dz/dy,samples=samples)


def control(source_ref, target):
    ak, = weapon_controls(['ak47'])['weapons']

    def run(observer,send,read,report,save):
        owner = report['local_player']
        cached = observer.actor_once(owner['pawn_index'],owner['pawn_wire_handle'])
        io.require(report['recording_kind'] == 'sourcetv' and observer.modules['client.dll']['sha256'] == CLIENT_SHA and
                   cached['weapon']['model_name'] == ak['model'] and
                   cached['pawn']['model_name'] == 'agents/models/tm_phoenix/tm_phoenix.vmdl' and
                   cached['pawn']['bone_order_sha256'] == 'FB4C9DDB3F4A7E65C4D2BBFB687CC94C9289564D827D5CD129800470EE725DE8',
                   'Matching current-model Phoenix and AK required')
        anchor = target['origin']
        heading = math.radians(target['heading'])
        forward = math.cos(heading),math.sin(heading)
        pitch,yaw,_ = target['view']
        cases = []
        report.update(ak_slope_source=source_ref,ak_slope_target=target,ak_slope_cases=cases)

        def observe():
            try:
                frame = observer.fast_actor(cached)
            except ValueError as error:
                if str(error) != 'Fast pose/frame changed across paired reads':
                    raise
                return None
            return dict(tick=frame['raw_clock']['tick_candidate'],origin=frame['pawn']['scene_origin'],
                        handle=frame['active_weapon_wire_handle'])

        def wait_for(seconds,predicate):
            deadline = time.monotonic()+seconds
            while time.monotonic()<deadline:
                state = observe()
                if state and predicate(state):
                    return state
                read(.003)
            return None

        trials = [(d,lead,coast) for d in (91,108) for lead,coast in
                  ((16,5),(18,6),(20,6),(20,7),(22,7),(24,8))]
        for index,(distance,lead,coast) in enumerate(trials,1):
            x,y = (anchor[i]-distance*forward[i] for i in range(2))
            z = anchor[2]+(y-anchor[1])*target['rise_per_y']
            case = dict(case=index,start=[x,y,z],release_lead=lead,coast_ticks=coast)
            cases.append(case)
            send('-forward','-sprint')
            read(.45)
            send(f'setpos {x:.6f} {y:.6f} {z+2:.6f}',f'setang {pitch:.6f} {target["heading"]:.6f} 0')
            read(.40)
            case['settled'] = wait_for(.4,lambda row: math.dist(row['origin'][:2],(x,y))<2)
            if not case['settled'] or abs(case['settled']['origin'][2]-z)>3:
                case['refusal'] = 'Installed ramp did not settle at the source floor height'
                save()
                continue
            send(f'echo CODEX_AK_SLOPE_{index}','+forward')
            try:
                case['released'] = wait_for(1.5,lambda row:
                    sum((anchor[i]-row['origin'][i])*forward[i] for i in range(2)) <= lead)
                if not case['released']:
                    case['refusal'] = 'Stock runner did not reach the release plane'
                    continue
                send('-forward',f'setang {pitch:.6f} {yaw:.6f} 0')
                stop = case['released']['tick']+coast
                case['walk'] = wait_for(.45,lambda row: row['tick']>=stop)
                if not case['walk']:
                    case['refusal'] = 'Stock runner did not reach the planned walk cue'
                    continue
                send('+sprint','+forward')
                read(.45)
            finally:
                send('-forward','-sprint')
                case['finish_clock'] = observer.clock()['tick_candidate']
                save()
        io.require(io.pin(source_ref['path']) == source_ref, 'Original slowdown changed during acquisition')
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    ref,target = source_target(args.source)
    return record(['--out',str(args.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,
                  capture_family='2000948',control_runner=control(ref,target),adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())

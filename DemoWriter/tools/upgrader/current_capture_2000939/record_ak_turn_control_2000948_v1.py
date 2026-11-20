"""Record the source turn approach and grouped right-input trials on stock Nuke."""

import argparse
import math
from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from ..numeric_report_io_v1 import document
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader


def attempt(observer,send,read,report,save,*,trace_ref,trace,handoff):
    ak, = weapon_controls(['ak47'])['weapons']
    owner = report['local_player']
    cached = observer.actor_once(owner['pawn_index'],owner['pawn_wire_handle'])
    io.require(report['recording_kind']=='sourcetv' and observer.modules['client.dll']['sha256']==CLIENT_SHA and
               cached['weapon']['model_name']==ak['model'] and
               cached['pawn']['model_name']=='agents/models/tm_phoenix/tm_phoenix.vmdl' and
               cached['pawn']['bone_order_sha256']=='FB4C9DDB3F4A7E65C4D2BBFB687CC94C9289564D827D5CD129800470EE725DE8',
               'Exact stock Phoenix AK recording required')
    rows = {r['source_tick']:r for r in trace['rows']}
    cut = handoff['tick']
    anchor = rows[cut]['source_origin']
    yaw = rows[cut-2]['source_eye']
    start_z = rows[min(rows)]['source_origin'][2]+2
    headings = rows[cut-2]['position_velocity'][:2]
    heading = math.atan2(headings[1],headings[0])
    cases = []
    report.update(ak_turn_trace=trace_ref,ak_turn_handoff=handoff,ak_turn_cases=cases)

    def observe():
        try:
            pose = observer.fast_actor(cached)
        except ValueError as error:
            if str(error) != 'Fast pose/frame changed across paired reads':
                raise
            return None
        return dict(tick=pose['raw_clock']['tick_candidate'],root=pose['pawn']['scene_origin'],
                    handle=pose['active_weapon_wire_handle'])

    for i,(distance,duty,lead) in enumerate(((87,3,4),(92,4,4),(97,5,4),(102,3,8),
                                           (107,4,8),(112,5,8),(92,4,0),(102,5,0)),1):
        x0 = anchor[0]-distance*math.cos(heading)
        y0 = anchor[1]-distance*math.sin(heading)
        case = dict(case=i,start=[x0,y0,start_z],yaw=yaw,right_ticks_per_eight=duty,lead=lead,
                    input_transitions=[])
        cases.append(case)
        send('-forward','-left','-right')
        read(.65)
        send(f'setpos {x0:.6f} {y0:.6f} {start_z:.6f}',f'setang 0 {yaw:.6f} 0')
        read(.50)
        settle_end = time.monotonic()+.45
        while time.monotonic()<settle_end:
            current = observe()
            if current and math.dist(current['root'][:2],(x0,y0))<2:
                case['settled'] = current
                break
            read(.004)
        if 'settled' not in case:
            case['refusal']='Requested approach position did not settle'
            save()
            continue
        send(f'echo CODEX_AK_TURN_{i}','+forward')
        start_tick = observer.clock()['tick_candidate']
        deadline = time.monotonic()+1.7
        left = right = False
        try:
            while time.monotonic()<deadline:
                state = observe()
                if state is None:
                    read(.002)
                    continue
                tick = state['tick']
                if 'turn' not in case and state['root'][1]>=anchor[1]-lead:
                    case['turn']=state
                if 'turn' in case and tick>=case['turn']['tick']+24:
                    break
                requested_left = 'turn' not in case and (tick-start_tick)%8<1
                requested_right = 'turn' in case and (tick-case['turn']['tick'])%8<duty
                if requested_left!=left:
                    send('+left' if requested_left else '-left')
                    left = requested_left
                    case['input_transitions'].append(dict(tick=tick,left=left))
                if requested_right!=right:
                    send('+right' if requested_right else '-right')
                    right = requested_right
                    case['input_transitions'].append(dict(tick=tick,right=right))
                read(.002)
        finally:
            send('-forward','-left','-right')
        case['finish_clock']=observer.clock()['tick_candidate']
        if 'turn' not in case:
            case['refusal']='Approach did not reach the source turn'
        save()
    io.require(io.pin(trace_ref['path'])==trace_ref,'Original turn trace changed during acquisition')


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('trace','candidate','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args()
    trace_ref,trace = document(args.trace)
    _,candidate = document(args.candidate)
    part, = [p for p in candidate['components']
             if 'direction_handoff' in p.get('source_stop_adaptation',{})]
    io.require(candidate['source_turn_comparison']['trace']==trace_ref and trace['source']==candidate['original'],
               'Exact source-aligned AK turn evidence required')
    def control(observer,send,read,report,save):
        attempt(observer,send,read,report,save,trace_ref=trace_ref,trace=trace,
                handoff=part['source_stop_adaptation']['direction_handoff'])
    return record(['--out',str(args.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,
                  capture_family='2000948',control_runner=control,adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())

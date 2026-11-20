"""Measure networked stock AK poses in admitted turn or slowdown controls."""

import argparse
from pathlib import Path

from ..apply_grounded_fade_cohort_v1 import dump
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..external_cs2_upgrader_v1 import wire
from ..numeric_report_io_v1 import document
from ..score_r22_network_contact_v1 import label_rows, paired_run
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader


AK = 'weapons/models/ak47/weapon_rif_ak47.vmdl'


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--study',type=Path,required=True)
    parser.add_argument('--player',required=True)
    parser.add_argument('--prediction',type=int,choices=(0,1),default=0)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    ref,study = document(args.study)
    slope = study['schema']=='stock-ak-slope-slowdown-selection.v1'
    record_source = study['control' if slope else 'recording']
    rec_ref,recording = document(record_source['path'])
    matches = sorted(study['matched_labels'])
    io.require((slope or study['schema']=='stock-ak-turn-study.2000948.v1') and rec_ref==record_source and
               recording['recorded_demo']==study['demo'] and 3<=len(matches)<=16 and len(set(matches))==len(matches),
               'Exact matched stock recording required')
    chosen = matches if slope else [matches[0],matches[len(matches)//2],matches[-1]]
    starts = [n-5 for n in chosen]
    data = Path(study['demo']['path']).read_bytes()
    last = max(t for _,cmd,t,_,_ in wire.frames(data) if cmd&~64==7)
    labels = min(41,last-starts[-1]-8)
    io.require(labels>=12,'Stock recording must extend past the last scored pose')
    code = capture(
        ['--control-recording',rec_ref['path'],'--follow-player',args.player,'--ticks',*map(str,starts),
         '--opening-tick','1','--fast','--exact-seek','--seek-timescale','.01','--observer-preroll-ticks','2',
         '--observer-modes','3','--fps-limit','30','--skip-owner-inventory','--label-boundaries','--gait-joints',
         '--run-timescale','.125','--fixed-frame-time','.0078125','--fixed-frame-time-during-run',
         '--run-seconds',str(labels/32),'--run-sample-limit','150','--out',str(args.out)],
        reader_class=OwnedReader,observer_validator=validate_observer_modes,capture_family='2000948',
        adapter_source=Path(__file__),adapter_dependencies=[args.study,Path(rec_ref['path'])],
        console_control=Control(args.prediction),exact_seek_waiter=wait_exact_seek,preroll_runner=advance_followed)
    if code:
        return code
    native_ref,native = paired_run(args.out/'result.json',study['demo'],args.prediction)
    cases = []
    for cut,paused,window in zip(chosen,native['samples'],native['running_windows'],strict=True):
        actor, = paused['actors']
        pawn = recording['local_player']['pawn_wire_handle']
        weapon = actor['active_weapon_wire_handle']
        io.require(paused['actual_paused_console_label']==window['paused_start_label']==cut-5 and
                   actor['source_wire_handle']==pawn and actor['weapon']['model_name']==AK,'Exact stock AK seek required')
        chosen_rows = label_rows(window,set(range(cut-3,cut+5)),pawn,weapon,weapon_model=AK)
        cases.append(dict(cut=cut,labels=[
            dict(label=t,named_step=r['label_boundary']['root_relative_max_joint_step'],
                 bone_step=r['label_boundary']['root_relative_max_bone_step'],
                 **({'joint':r['label_boundary']['root_relative_max_joint']} if slope else {}))
            for t,r in sorted(chosen_rows.items())]))
    name = 'slowdown' if slope else 'turn'
    print(dump(args.out/f'{name}-pose-comparison.json',dict(schema=f'stock-ak-{name}-pose.2000948.v1',producer=io.pin(__file__),
                native=native_ref,study=ref,networked_prediction=args.prediction,cases=cases)),flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

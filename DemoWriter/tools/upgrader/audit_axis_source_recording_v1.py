"""Run complete source-only audits for one closed declared axis recording."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--control',type=Path,required=True)
    parser.add_argument('--design',type=Path,required=True)
    parser.add_argument('--mode',choices=('settled','landing'),required=True)
    args=parser.parse_args(argv)
    cr,control=io.document(args.control);dr,_=io.document(args.design)
    io.require(control['owned_process_closed'] and control['process_exit_code']==0
        and control['state']=='observations_collected' and control['planned_weapon_control']['settings_restored'],
        'Closed complete unchanged-source acquisition required')
    base=args.control.parent;out=Path(str(base)+'.preflight.json')
    io.require(out.is_absolute() and out.is_relative_to(io.SCRATCH) and not out.exists(),
               'Fresh Dockcase source preflight required')
    report=dict(schema='axis-source-recording-preflight.v1',producer=io.pin(__file__),control=cr,
                design=dr,mode=args.mode,state='starting',stages=[],native_pose_outputs_used=False,
                conversion_qualified=False)
    def save():
        with out.open('w',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2);stream.write('\n')
    def run(module,arguments):
        command=[sys.executable,'-B','-m','tools.upgrader.'+module,*map(str,arguments)]
        child=subprocess.run(command,capture_output=True,text=True,timeout=300)
        report['stages'].append(dict(command=command,exit_code=child.returncode,
            stdout=child.stdout[-2000:],stderr=child.stderr[-4000:]));save()
        io.require(child.returncode==0,'Source audit refused: '+module+' '+child.stderr[-2000:])
    try:
        save();timeline=Path(str(base)+'.timeline.json');motion=Path(str(base)+'.motion.json')
        ground=Path(str(base)+'-ground');forecast=Path(str(base)+'.forecast-v3.json')
        run('current_capture_2000939.audit_planned_control_timeline_2000947_v1',
            ['--control',args.control,'--out',timeline])
        run('current_capture_2000939.audit_planned_control_motion_2000947_v1',
            ['--timeline',timeline,'--out',motion])
        mr,m= document(motion);local=control['local_player']
        run('audit_source_ground_history_v1',['--demo',control['recorded_demo']['path'],
            '--pawn',local['pawn_index'],'--wire',local['pawn_wire_handle'],
            '--last',max(r['tick']for w in m['windows']for r in w['rows']),'--out',ground])
        run('inspect_draw_control_coverage_v3',['--timeline',timeline,'--motion',motion,
            '--design',args.design,'--start-draw-age',19 if args.mode=='settled'else 23,'--out',forecast])
        report.update(state='all_source_fields_checked',timeline=io.pin(timeline),motion=mr,
            ground=io.pin(ground/'result.json'),forecast=io.pin(forecast))
        io.require(io.pin(args.control)==cr and io.pin(args.design)==dr,'Source parents changed')
        save()
    except BaseException as error:
        report.update(state='failed',error=str(error));save();raise
    print(json.dumps(dict(report=io.pin(out),state=report['state'])))


if __name__=='__main__':main()

"""Separate source yaw and pitch inside an unchanged angular-magnitude group.

Source sample clocks and original angles supply every value. No measured bone
value chooses a bin, threshold, reference or replacement pose.
"""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .native_label_seam_screen_v1 import wrapped_step


def axes(before, after):
    elapsed=(after['observed_time']-before['observed_time'])*64
    io.require(math.isfinite(elapsed) and elapsed>0, 'Positive observed source-sampler span required')
    values={}
    for name in ('yaw','pitch'):
        a,b=before['source_sampled_relative_aim'][name],after['source_sampled_relative_aim'][name]
        io.require(all(type(v)in(int,float) and math.isfinite(v) for v in (a,b)), 'Finite original source Aim angles required')
        values[name+'_step_per_observer_tick']=wrapped_step(a,b)/elapsed
    return dict(elapsed_nominal_ticks=elapsed,**values)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('support','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);sr,support=io.document(args.support)
    rr,comparison=document(support['comparison']['path'])
    io.require(rr==support['comparison'] and not support['measured_bone_values_used'], 'Exact source-only support audit required')
    parents={Path(r['phase']['path']).name.removesuffix('.phase.json'):r['phase'] for r in support['reference_source_parents']}
    cache={};details=[]
    def phase_at(ref):
        if ref['sha256']not in cache:
            actual,phase=document(ref['path']);io.require(actual==ref,'Source phase parent changed')
            first={}
            for row in phase['rows']:first.setdefault(row['label'],row)
            cache[ref['sha256']]=first
        return cache[ref['sha256']]
    primary=phase_at(comparison['datasets'][0]['phase_audit'])
    for failed in support['failed_pairs']:
        rows=[]
        for point in failed['source_only_reference_points']:
            ref=parents[point['reference']];first=phase_at(ref);label=point['label']
            rows.append(dict(reference=ref,label=label,**axes(first[label-1],first[label])))
        lo,hi=failed['pair'];target=axes(primary[lo],primary[hi])
        stats={name:[min(r[name]for r in rows),max(r[name]for r in rows)]
               for name in ('yaw_step_per_observer_tick','pitch_step_per_observer_tick')}
        details.append(dict(pair=[lo,hi],target=target,reference_pairs=len(rows),reference_ranges=stats,references=rows))
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase source-axis audit required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='source-aim-axis-support-diagnostic.v1',producer=io.pin(__file__),support=sr,
        comparison=rr,failed_pairs=details,measured_bone_values_used=False,
        existing_magnitude_groups_changed=False,thresholds_changed=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),failures=[{k:v for k,v in r.items()if k!='references'}for r in details])))


if __name__=='__main__':main()

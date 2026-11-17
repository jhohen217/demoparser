"""Split a world-weapon grip difference into body and attachment transforms.

Hand-to-attachment agreement does not prove an attachment or animation fix.
This is a cached-pose diagnostic; renderer submission and original pose accuracy
need their own evidence. The physical hand_R and wpn bones are used explicitly.
"""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .native_pose_repeatability_v1 import samples
from .readonly_pose_metrics_v1 import conjugate, unit, rotate, multiply, angle


def relative(left, right):
    for row in (left, right):
        io.require(len(row)==8 and all(type(v)in(int,float)and math.isfinite(v)for v in row)
                   and .8<=sum(v*v for v in row[4:8])<=1.2,'Finite physical bone transform required')
    inverse=conjugate(unit(left[4:8]))
    return dict(position=rotate(inverse,[right[i]-left[i]for i in range(3)]),
                quaternion=multiply(inverse,unit(right[4:8])))


def transforms(pawn, weapon):
    for pose in (pawn, weapon):
        io.require(pose['bone_count']>0 and len(pose['records'])==len(pose['names'])==pose['bone_count'],
                   'Complete named physical pose required')
    io.require(all(pawn['names'].count(n)==1 for n in ('hand_R','wpn')),'Unique physical hand and weapon attachment bones required')
    root=pawn['records'][0];hand=pawn['records'][pawn['names'].index('hand_R')]
    attachment=pawn['records'][pawn['names'].index('wpn')];model=weapon['records'][0]
    return {name:relative(a,b)for name,a,b in (
        ('root_to_hand',root,hand),('root_to_attachment',root,attachment),
        ('hand_to_attachment',hand,attachment),('attachment_to_weapon',attachment,model),
        ('hand_to_weapon',hand,model))}


def compare(left_pawn, left_weapon, right_pawn, right_weapon):
    for a,b in ((left_pawn,right_pawn),(left_weapon,right_weapon)):
        io.require(all(a[k]==b[k]for k in ('model_name','names','parents','bone_order_sha256')),
                   'Matching model and rig identities required')
    left,right=transforms(left_pawn,left_weapon),transforms(right_pawn,right_weapon)
    return {name:dict(position_error=math.dist(a['position'],right[name]['position']),
        angle_error_degrees=angle(a['quaternion'],right[name]['quaternion']),left=a,right=right[name])for name,a in left.items()}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--left',type=Path,required=True);p.add_argument('--right',type=Path,required=True)
    p.add_argument('--left-ticks',type=int,nargs='+',required=True);p.add_argument('--right-ticks',type=int,nargs='+',required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(1<=len(a.left_ticks)==len(a.right_ticks)<=64 and all(t>=2 for t in a.left_ticks+a.right_ticks),
               'Bounded paired sample ticks required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));io.require(not a.out.exists(),'Fresh decomposition report required')
    lr,left=document(a.left);rr,right=document(a.right);ls,rs=samples(left),samples(right)
    rows=[]
    for lt,rt in zip(a.left_ticks,a.right_ticks):
        actors=[]
        for lookup,tick in ((ls,lt),(rs,rt)):
            selected=[v for k,v in lookup.items()if k[2:]==(tick,3)]
            io.require(len(selected)==1,'One exact world-pose actor per selected tick required')
            actors.append(selected[0][1])
        la,ra=actors
        rows.append(dict(left_tick=lt,right_tick=rt,transforms=compare(la['pawn'],la['weapon'],ra['pawn'],ra['weapon']),
            left_gameplay_state=la['native_weapon_state']['values'],right_gameplay_state=ra['native_weapon_state']['values'],
            left_clock=la['raw_clock'],right_clock=ra['raw_clock']))
    report=dict(schema='world-weapon-grip-decomposition.v1',producer=io.pin(__file__),left=lr,right=rr,rows=rows,
        scope='World camera3 cached-pose transform chain only. Source motion, view/body angles, action phase, graph history and renderer behavior need independent matching.',
        conversion_qualified=False,promoted=False)
    a.out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(rows=len(rows),report=str(a.out))))


if __name__=='__main__':main()

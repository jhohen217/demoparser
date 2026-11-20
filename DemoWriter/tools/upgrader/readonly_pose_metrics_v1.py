"""Compact root-relative pose measurements; no native process access."""
import math


# Named joint diagnostics are additional measurements, not a claim that all
# other bones are invisible. Keep the all-bone maximum alongside this subset.
JOINTS = frozenset(['pelvis', 'spine_0', 'spine_1', 'spine_2', 'spine_3', 'neck_0', 'head_0']+
                   [name+'_'+side for name in ('clavicle','arm_upper','arm_lower','hand',
                                               'leg_upper','leg_lower','ankle') for side in ('L','R')])
GAIT_JOINTS = ('pelvis', 'leg_lower_L', 'leg_lower_R', 'ankle_L', 'ankle_R')


def unit(q):
    length = math.sqrt(sum(x*x for x in q))
    if not math.isfinite(length) or length < .5:
        raise ValueError('Invalid pose quaternion')
    return [x/length for x in q]


def conjugate(q):
    return [-q[0], -q[1], -q[2], q[3]]


def multiply(a, b):
    x,y,z,w=a; X,Y,Z,W=b
    return [w*X+x*W+y*Z-z*Y, w*Y-x*Z+y*W+z*X,
            w*Z+x*Y-y*X+z*W, w*W-x*X-y*Y-z*Z]


def rotate(q, vector):
    return multiply(multiply(q, [*vector, 0]), conjugate(q))[:3]


def angle(a, b):
    return math.degrees(2*math.acos(min(1., abs(sum(x*y for x,y in zip(unit(a),unit(b)))))))


def relative_records(pose):
    root=pose['records'][0]; inverse=conjugate(unit(root[4:8]))
    return [(rotate(inverse,[row[i]-root[i] for i in range(3)]),
             multiply(inverse,unit(row[4:8]))) for row in pose['records']]


def gait_joint_positions(pose):
    """Measure world and root-relative positions from the same cached pose."""
    return joint_positions(pose, GAIT_JOINTS)


def joint_positions(pose, names):
    root = pose['records'][0]
    inverse = conjugate(unit(root[4:8]))
    by_name = dict(zip(pose['names'], pose['records']))
    result = {}
    for name in names:
        if name not in by_name:
            raise ValueError(f'Gait trace requires joint {name}')
        world = list(by_name[name][:3])
        result[name] = {
            'world': world,
            'root_relative': rotate(inverse, [world[i] - root[i] for i in range(3)]),
        }
    return result


def compact_pose(actor, previous=None):
    pawn,weapon=actor['pawn'],actor['weapon']
    anchor=pawn['records'][pawn['names'].index('wpn')]; root=weapon['records'][0]
    row=dict(pawn=actor['index'],pawn_wire_handle=actor['source_wire_handle'],
             active_weapon_wire_handle=actor['active_weapon_wire_handle'],
             pawn_model=pawn['model_name'],weapon_model=weapon['model_name'],
             bone_order_sha256=pawn['bone_order_sha256'],
             pawn_root=pawn['records'][0][:3],
             weapon_root_to_pawn_wpn_distance=math.dist(anchor[:3],root[:3]),
             weapon_root_to_pawn_wpn_angle_degrees=angle(anchor[4:8],root[4:8]),
             graph_fields=actor['graph_fields'])
    if previous:
        pawn_matches=(actor['pawn_full_handle']==previous['pawn_full_handle'] and
                      pawn['bone_order_sha256']==previous['pawn']['bone_order_sha256'])
        weapon_matches=(actor['active_weapon_full_handle']==previous['active_weapon_full_handle'] and
                        weapon['bone_order_sha256']==previous['weapon']['bone_order_sha256'])
        row.update(previous_lifetime_and_models_match=pawn_matches and weapon_matches,
                   previous_pawn_lifetime_and_model_match=pawn_matches,
                   previous_weapon_lifetime_and_model_match=weapon_matches)
        if pawn_matches:
            old=relative_records(previous['pawn']);new=relative_records(pawn)
            distances=[math.dist(a[0],b[0]) for a,b in zip(old,new)]
            angles=[angle(a[1],b[1]) for a,b in zip(old,new)]
            maximum=max(range(len(distances)),key=distances.__getitem__)
            row.update(world_root_step=math.dist(previous['pawn']['records'][0][:3],pawn['records'][0][:3]),
                       root_relative_max_bone_step=max(distances),
                       root_relative_max_bone=pawn['names'][maximum],
                       root_relative_max_angle_degrees=max(angles))
            joints=[i for i,name in enumerate(pawn['names']) if name in JOINTS]
            if joints:
                at=max(joints,key=distances.__getitem__)
                row.update(named_joint_count=len(joints),root_relative_max_joint_step=distances[at],
                           root_relative_max_joint=pawn['names'][at],
                           root_relative_max_joint_angle_degrees=max(angles[i] for i in joints))
    return row


class LabelPoseTracker:
    """Compare first accepted poses across labels; preserve sampling limitations."""
    def __init__(self):
        self.label=None;self.actor=None

    def observe(self,actor,label):
        if self.label is not None and label<self.label:raise ValueError('Running pose labels went backward')
        if label==self.label:return None
        result=None
        if self.actor is not None:
            metrics=compact_pose(actor,self.actor)
            result={k:v for k,v in metrics.items() if k.startswith(('root_relative_','previous_')) or
                    k in ('world_root_step','named_joint_count')}
            result.update(previous_demo_label=self.label,demo_label=label,label_delta=label-self.label)
        self.label=label;self.actor=actor
        return result

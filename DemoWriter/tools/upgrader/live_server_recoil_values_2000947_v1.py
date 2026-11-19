"""Explicit observed-server clock and bounded effective-Aim comparison model."""
from .source_aim_values_v1 import f32
from .recoil_clock_values_2000947_v1 import nonpredictable_time
from .recoil_evaluator_values_2000947_v1 import service

def evaluate(row):
    r=row['server_recoil'];rules=r['rules']
    when=nonpredictable_time(r['global_tick'],r['global_fraction'],world_group=r['owner_world'],
        total_paused_ticks=rules['total_paused_ticks']if rules else 0,
        pause_start_tick=rules['pause_start_tick']if rules else 0,
        game_paused=rules['game_paused']if rules else False,rules_present=rules is not None)
    # The current server getter has no predictable-pawn clock dispatch.
    punch=service(r['predictable'],r['unpredictable'],when,doubled=True)if not r['damage_bypass_raw']else dict(angle=[0.,0.,0.],damage_bypassed=True)
    summed=[f32(f32(row['eye_angles'][i])+punch['angle'][i])for i in(0,1)]
    if not all(-180<=v<=180 for v in summed):raise ValueError('Native angle wrapping branch is outside this declared comparison domain')
    return dict(evaluation_time=when,punch=punch,yaw=summed[1],pitch=max(f32(-89.9),min(f32(89.9),summed[0])),
        old_source_mapping_qualified=False)

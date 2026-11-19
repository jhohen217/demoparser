"""Current effective Aim using bases from the immediately preceding server tick.

The V1 same-snapshot hypothesis failed at firing transitions. This explicit
temporal policy is tested on a new recording; missing ticks are not filled.
This is not a packet-label offset or an old-source mapping certificate.
"""
import copy
from .live_server_recoil_values_2000947_v1 import evaluate as current_clock_evaluate

def evaluate(row,previous):
    if previous is None or row['global_tick_candidate']!=previous['global_tick_candidate']+1:
        raise ValueError('Immediately preceding observed server tick required; missing input history is not inferred')
    if any(row[k]!=previous[k]for k in('pawn_full_handle','controller_full_handle','pawn','controller')):
        raise ValueError('Same server pawn/controller lifetime required')
    if row['server_recoil']['damage_bypass_raw']or previous['server_recoil']['damage_bypass_raw']:
        raise ValueError('DamageReact transition is outside this declared live comparison')
    inputs=copy.deepcopy(row)
    for branch in('predictable','unpredictable'):inputs['server_recoil'][branch]=copy.deepcopy(previous['server_recoil'][branch])
    result=current_clock_evaluate(inputs)
    result.update(base_input_global_tick=previous['global_tick_candidate'],clock_input_global_tick=row['global_tick_candidate'],
        current_base_differs=any(previous['server_recoil'][k]!=row['server_recoil'][k]for k in('predictable','unpredictable')),
        source_packet_clock_mapping_qualified=False)
    return result

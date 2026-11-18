"""Measure all-pawn source phase admission without emitting partial demos."""
import argparse
import collections
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .timing_signal_deltas_v1 import expand_signals
from .demo_file_io_v1 import pin_demo


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('trace','signals','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);tr,trace=io.document(a.trace);sr,signals=io.document(a.signals)
    io.require(trace['signals']==sr and pin_demo(signals['source']['path'])==signals['source'],
               'Same unchanged original source signal binding required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));actors=[];totals=collections.Counter()
    for entry in trace['actors']:
        ar,actions=io.document(entry['body_action_intents']['path']);rr,raw=io.document(actions['source_signals']['path'])
        io.require(ar==entry['body_action_intents']and rr==actions['source_signals']and
            actions['observed_ticks_source']==sr and actions['native_recipes_used_as_inputs']is False,
            'Original source-only current phase inputs required')
        changes=actions['changes'];index=0;counts=collections.Counter();gaps=[];lives=[];last_alive=False
        for state in expand_signals(raw['changes'],signals['observed_ticks']):
            tick=state['tick']
            while index+1<len(changes)and changes[index+1]['tick']<=tick:index+=1
            current=changes[index];io.require(current['tick']<=tick,'Unseeded source phase timeline')
            alive=state['pawn']['m_lifeState']==0;counts['observed_rows']+=1
            if alive:
                counts['living_rows']+=1
                if not last_alive:lives.append(dict(first=tick,last=tick,already_alive_at_demo_opening=tick==signals['observed_ticks'][0]))
                else:lives[-1]['last']=tick
                if current['current_phase_available']:
                    io.require(current['handle']==state['handle'],'Phase weapon generation differs from original source')
                    counts['known_current_phases']+=1
                    if current['outgoing_unqualified']:counts['known_current_with_outgoing_gap']+=1
                else:
                    reason=current['source_gap_reason'];counts['missing_current_phases']+=1
                    if gaps and gaps[-1]['end']+1==tick and gaps[-1]['reason']==reason:gaps[-1]['end']=tick;gaps[-1]['observed_rows']+=1
                    else:gaps.append(dict(start=tick,end=tick,reason=reason,observed_rows=1))
            else:counts['dead_rows']+=1
            last_alive=alive
        io.require(counts['known_current_phases']==actions['counts']['known_current_phases'],
                   'Known phase count includes an unaccounted nonliving interval')
        totals.update(counts);actors.append(dict(actor=entry['actor'],actions=ar,signals=rr,counts=dict(counts),
            living_episodes=lives,missing_current_phase_spans=gaps,source_phase_complete=not gaps,
            graph_allocation_or_death_policy_qualified=False))
    io.require(len(actors)==len(signals['actors'])and len({x['actor']['pawn_wire']for x in actors})==len(actors),
               'Full unique original roster required')
    result=dict(schema='source-body-phase-admission.v1',producer=io.pin(__file__),trace=tr,signals=sr,
        original_source=signals['source'],actors=actors,counts=dict(totals),
        all_living_current_phases_available=totals['missing_current_phases']==0,
        limitations='Current phase admission only. Known incoming phases do not close outgoing FP gaps. No native body, graph/cache birth/death, original pose accuracy or production graft admission is implied.',
        native_execution=False,DEM_written=False,conversion_qualified=False,promoted=False)
    a.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(json.dumps(dict(counts=dict(totals),
        phase_complete_pawns=[r['actor']['pawn']for r in actors if r['source_phase_complete']],
        incomplete=[dict(pawn=r['actor']['pawn'],gaps=r['missing_current_phase_spans'])for r in actors if not r['source_phase_complete']])))
    return 0


if __name__=='__main__':raise SystemExit(main())

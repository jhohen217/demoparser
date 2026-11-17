"""Prove removal of one exact weapon generation at a dense source edge."""
from .current_capture_2000938 import destination_dockcase_v1 as io


def exact_deletion(events,generation,tick):
    identity=tuple(generation[k]for k in('entity','class_id','serial','class_name'))
    # The clip's initial full snapshot can be the only creation evidence for
    # an entity already alive before recording. Later snapshots are likewise
    # explicit generation observations, not synthetic delta creates.
    rows=[r for r in events if r['entity']==identity[0]]
    io.require(type(tick)is int and tick>0,'Dense deletion edge required')
    io.require(all(type(r['tick'])is int for r in rows)
        and [r['tick']for r in rows]==sorted(r['tick']for r in rows),'Chronological lifetime evidence required')
    previous=[r for r in rows if r['tick']<tick]
    io.require(previous and previous[-1]['kind']=='create'and
        tuple(previous[-1][k]for k in('entity','class_id','serial','class_name'))==identity,
        'Deleted predecessor was not the exact live generation immediately before the edge')
    now=[r for r in rows if r['tick']==tick]
    io.require(len(now)==1 and not now[0]['checkpoint'] and now[0]['kind']=='delete'and
        tuple(now[0][k]for k in('entity','class_id','serial','class_name'))==identity,
        'One exact same-tick deletion without slot reuse required')
    return dict(event=now[0],last_live_tick=tick-1,current_snapshot_present=False,
                live_generation_evidence=previous[-1])

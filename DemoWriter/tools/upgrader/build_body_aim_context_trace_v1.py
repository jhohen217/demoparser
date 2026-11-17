"""Build complete per-pawn Aim context histories from source item/life signals.

This stage emits compact evaluated inputs, not graph state or demo bytes.
Source graph epochs are independently audited on the candidate; item names
come from its source-bound timing trace and current installed item schema.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .timing_signal_deltas_v1 import expand_signals
from .aim_weapon_context_2000943_v1 import AimWeaponContexts
from .body_aim_lifetime_sequence_v1 import BodyAimLifetimeSequence


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--signals',type=Path,required=True)
    p.add_argument('--graph-epochs',type=Path,required=True)
    p.add_argument('--timing-trace',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args(argv);fresh_directory(args.out)
    sr,signals=io.document(args.signals);er,epochs=io.document(args.graph_epochs);tr,timing=io.document(args.timing_trace)
    io.require(signals['schema']=='legacy-timing-signals.v1'and epochs['schema']=='r22-body-graph-epoch-audit.v1'
        and timing['schema']=='legacy-built-timing-trace.v1','Qualified source input schemas required')
    io.require(epochs['signals']==sr and timing['signals']==sr and timing['source']==signals['source']
        and not epochs['missing'],'Source signals, graph epochs and item catalog belong to different inputs')
    io.require(pin_demo(signals['source']['path'])==signals['source']and pin_demo(epochs['source']['path'])==epochs['source'],
        'Source or audited candidate changed')
    contexts=AimWeaponContexts.current();names={r['item_def_index']:r['name']for r in timing['item_catalog']['items']}
    io.require(timing['item_catalog']['vpk']==contexts.vpk,'Source item identities refer to other installed assets')
    args.out.mkdir();actors=[];totals=collections.Counter()
    for entry in signals['actors']:
        ref,source=io.document(entry['signals']['path']);io.require(ref==entry['signals'],'Actor source signals changed')
        actor=entry['actor'];wire=actor['pawn_wire'];history=epochs['epochs'][str(actor['pawn'])];at=0
        sequence=BodyAimLifetimeSequence(contexts,pawn_wire=wire,initial_context=contexts.cold_context())
        changes=[];snapshots=[];previous=None;counts=collections.Counter();last_alive=False
        for state in expand_signals(source['changes'],signals['observed_ticks']):
            tick=state['tick']
            while at+1<len(history)and history[at+1]['tick']<=tick:at+=1
            epoch=history[at];io.require(epoch['tick']<=tick,'Graph epoch history starts after a source snapshot')
            pawn=state['pawn'];alive=pawn['m_iHealth']>0 and pawn['m_lifeState']==0
            fields=state['weapon'];weapon=None
            if fields is not None:
                item=fields['m_iItemDefinitionIndex'];io.require(item in names,'Unresolved source weapon item')
                weapon=names[item]
            before=sequence.snapshot()
            current=sequence.advance(tick,pawn_wire=wire,weapon=weapon,
                graph_iteration=epoch['graph_iteration'],alive=alive)
            row=dict(handle=state['handle'],weapon=weapon,alive=alive,
                     graph_iteration=epoch['graph_iteration'],source_recipe_version=epoch['recipe_version'],context=current)
            counts['source_snapshots']+=1;counts['live'if alive else'dead']+=1
            if alive and not last_alive:
                counts['alive_entries']+=1
                if before['tick']is not None and before['context']['type']!=0 and current['type']==before['context']['type']:
                    counts['alive_entries_retaining_nonzero_subtype']+=1
            if before['graph_iteration']is not None and before['graph_iteration']!=epoch['graph_iteration']:
                counts['graph_epoch_resets']+=1
            if previous is None or previous!=row:changes.append(dict(tick=tick,**row));previous=row
            if tick in signals['checkpoints']:snapshots.append(sequence.snapshot())
            last_alive=alive
        io.require(counts['source_snapshots']==entry['observed_samples'],'Actor history does not cover every source snapshot')
        data=dict(schema='body-aim-context-actor-trace.v1',actor=actor,source=ref,changes=changes,
                  counts=dict(counts),checkpoints=snapshots)
        dest=args.out/(str(actor['pawn'])+'-'+str(wire>>14)+'.json')
        dest.write_text(json.dumps(data,indent=2)+'\n')
        actors.append(dict(actor=actor,trace=io.pin(dest),counts=dict(counts),change_records=len(changes)))
        totals.update(counts)
    io.require(totals['source_snapshots']==epochs['audited_count'],'Graph/source snapshot coverage differs')
    contexts.check_unchanged()
    result=dict(schema='source-body-aim-context-trace.v1',producer=io.pin(__file__),signals=sr,graph_epochs=er,
        timing_trace=tr,source=signals['source'],candidate_epoch_source=epochs['source'],contexts=contexts.receipt(),
        lifetime_source=io.pin(Path(__file__).with_name('body_aim_lifetime_sequence_v1.py')),
        actors=actors,counts=dict(totals),
        reset_policy='Preserve context through death, respawn, round restart and serialization checkpoints while the pawn/graph generation persists. Reset only on a proved new graph/initialization.',
        initial_context_basis='Native constructed Aim-node zero state at target entity/graph creation; original pre-demo server history is not reconstructed.',
        scope='Context inputs only. Source recipe readiness, all action blends, pose caches, initial history, seams and output bytes still need qualification.',
        DEM_written=False,native_pose_qualified=False,conversion_qualified=False,promoted=False)
    (args.out/'trace.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(counts=dict(totals),actors=len(actors),report=str(args.out/'trace.json'))))
    return 0


if __name__=='__main__':raise SystemExit(main())

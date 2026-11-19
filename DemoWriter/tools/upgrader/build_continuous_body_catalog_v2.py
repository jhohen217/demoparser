"""Keep inclusive controller angles separate from canonical demo wire angles.

The current controller can produce+180;the checked writer requires[-180,180).
Preserve the internal controller digest and any changed request explicitly,
then pass only canonical wire requests to the existing checked encoder.
"""
import hashlib
import json
from pathlib import Path
import sys
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .source_state_deltas_v1 import canonical
from .body_frame_draft_policy_v1 import wrap
from . import build_continuous_body_catalog_v1 as builder


def main(argv=None):
    args=list(sys.argv[1:]if argv is None else argv);builder.main(args)
    io.require(args.count('--out')==1,'One explicit output directory required')
    directory=Path(args[args.index('--out')+1]);path=directory/'draft.json';_,result=document(path)
    source_builder=result['producer'];total_aliases=0;changed=0;examples=[]
    for entry in result['actors']:
        actor_path=Path(entry['catalog']['path']);ref,actor=document(actor_path);io.require(ref==entry['catalog'],'Complete internal draft actor required')
        aliases=0;digest=hashlib.sha256()
        for row in actor['rows']:
            requested=row['converted'];wire=[wrap(v)for v in requested]
            if canonical(wire)!=canonical(requested):
                row['controller_angle_request']=requested;aliases+=1
                if len(examples)<16:examples.append(dict(pawn=entry['actor']['pawn'],label=row['label'],controller=requested,wire=wire))
            row['converted']=wire;digest.update(canonical(row)+b'\n')
        local_changed=sum(canonical(r['converted'])!=canonical(r['original'])for r in actor['rows']);changed+=local_changed
        actor['counts']['changed_cells']=local_changed;actor['canonical_wire_alias_cells']=aliases;actor['canonical_row_digest']=digest.hexdigest().upper()
        with actor_path.open('w',encoding='utf8')as stream:json.dump(actor,stream,separators=(',',':'))
        entry.update(catalog=io.pin(actor_path),changed=local_changed,canonical_wire_alias_cells=aliases,canonical_row_digest=actor['canonical_row_digest']);entry['counts']['changed_cells']=local_changed
        total_aliases+=aliases
    result.update(schema='continuous-body-draft-catalog.v2',producer=io.pin(__file__),source_builder=source_builder,changed_cells=changed,
        canonical_wire_alias_cells=total_aliases,canonical_wire_alias_examples=examples,
        internal_digest_role='state_and_angle_digest is the original inclusive controller state/request digest. canonical_row_digest independently binds the final wire requests.',
        wire_angle_role='Only converted is canonicalized to[-180,180). A changed inclusive request is preserved as controller_angle_request. Original source angles remain unchanged.')
    result['decision_counts']['changed_cells']=changed
    with path.open('w',encoding='utf8')as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(report=io.pin(path),cells=result['source_cells'],jumps=result['recorded_jumps_consumed'],wire_alias_cells=total_aliases)))


if __name__=='__main__':main()

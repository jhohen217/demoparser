"""Discover timing/events for every clip in the two native body resource tables.

The fixed resource map supplies exact names and indices. Read installed VPK
payloads through one bounded metadata helper; retain compact JSON only.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v1 import ResourceIndexMap
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from .clip_metadata_stream_v1 import export_batch


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--exporter',type=Path,required=True)
    p.add_argument('--vrf-library',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args(argv);fresh_directory(args.out)
    resources=ResourceIndexMap.current();exporter=io.pin(args.exporter)
    libraries=[io.opened(args.vrf_library/name,roots=(args.vrf_library,))[0]
               for name in('ValveResourceFormat.dll','ValveKeyValue.dll')]
    vpk=io.GAME/'csgo/pak01_dir.vpk';vpk_ref=io.pin(vpk)
    io.require(vpk_ref==resources.document['environment']['vpk'],'Resource map belongs to different VPK')
    entries,data_start=vpk_entries(vpk.read_bytes())
    selected=[r for r in resources.document['resources']if r['name'].endswith('.vnmclip_c')]
    io.require(selected and all(r['name']in entries for r in selected),'Mapped body clip is absent from installed assets')
    args.out.mkdir();batches=[];counts=collections.Counter();events=collections.Counter();skeletons=collections.Counter()
    pending=[];pending_bytes=0;proofs={};bindings={r['name']:r for r in selected}
    def flush():
        nonlocal pending,pending_bytes
        if not pending:return
        result=export_batch(pending,exporter=args.exporter,vrf_library=args.vrf_library)
        rows=[]
        for row in result:
            name=row['name'];meta=row['metadata'];binding=bindings[name]
            rows.append(dict(**row,source=proofs.pop(name),resource_id_hex=binding['resource_id_hex'],indices=binding['indices']))
            counts['clips']+=1;skeletons[meta['m_skeleton']]+=1
            counts['events']+=len(meta['m_events'])
            for event in meta['m_events']:events[event.get('m_ID',event.get('_class','unknown'))]+=1
            for context in binding['indices']:counts['context_'+context]+=1
        path=args.out/('clips-'+str(len(batches)).zfill(3)+'.json')
        raw=(json.dumps(dict(schema='body-clip-event-batch.v1',clips=rows),indent=2)+'\n').encode()
        io.require(len(raw)<=2*1024**2,'Compact body metadata batch exceeds budget')
        path.write_bytes(raw);batches.append(io.pin(path));print('clips',counts['clips'],flush=True)
        pending=[];pending_bytes=0
    for binding in selected:
        name=binding['name'];raw,source=read_vpk_entry(vpk,data_start,entries[name])
        if pending and(len(pending)==32 or pending_bytes+len(raw)>32*1024**2):flush()
        pending.append((name,raw));pending_bytes+=len(raw);proofs[name]=source
    flush();io.require(not proofs,'Unconsumed body clip payload')
    io.require(io.pin(vpk)==vpk_ref and io.pin(args.exporter)==exporter,'Clip export environment changed')
    for ref in libraries:io.require(io.opened(ref['path'],roots=(args.vrf_library,))[0]==ref,'VRF dependency changed')
    report=dict(schema='body-clip-event-catalog.2000943.v1',producer=io.pin(__file__),
                reader=io.pin(Path(__file__).with_name('clip_metadata_stream_v1.py')),
                resource_map=resources.reference,vpk=vpk_ref,exporter=exporter,libraries=libraries,
                batches=batches,counts=dict(counts),event_ids=dict(events),skeletons=dict(skeletons),
                compiled_clip_files_written=0,pose_dumps_written=0,frames_saved=0,
                scope='Complete installed metadata for the mapped body clip tables. Events retain their original normalized time representation; no action selection, graph evaluation or native pose accuracy is inferred.',
                conversion_qualified=False)
    path=args.out/'catalog.json';path.write_text(json.dumps(report,indent=2)+'\n')
    print(io.pin(path));return 0


if __name__=='__main__':raise SystemExit(main())

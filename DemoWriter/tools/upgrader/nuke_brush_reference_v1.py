"""Build and validate a geometry-keyed current Nuke window-model reference."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zlib

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import vpk_entries
from tools.source2_resource_id import resource_id


SIGNATURE_FIELDS = ['m_cellX','m_cellY','m_cellZ','m_vecX','m_vecY','m_vecZ','m_angRotation',
                    'm_nCollisionGroup','m_vecMins','m_vecMaxs','m_usSolidFlags','m_nSolidType',
                    'm_vecSpecifiedSurroundingMins','m_vecSpecifiedSurroundingMaxs']
WINDOW = re.compile(r'maps/de_nuke/entities/(\d+)_window_additive_\1_2\.vmdl_c')


def map_payloads(paths=None):
    path=io.GAME/'csgo/maps/de_nuke.vpk';io.ordinary_path(path,(io.GAME,))
    with path.open('rb') as stream:
        before=os.fstat(stream.fileno())
        io.require(0 < before.st_size <= 1024**3,'Bounded current map archive required')
        digest=hashlib.sha256()
        while block:=stream.read(1024**2):digest.update(block)
        stream.seek(0);header=stream.read(28);tree=struct.unpack_from('<I',header,8)[0]
        io.require(tree<=16*1024**2,'Bounded map VPK tree required')
        entries,start=vpk_entries(header+stream.read(tree))
        wanted=sorted(p for p in entries if WINDOW.fullmatch(p)) if paths is None else sorted(set(paths))
        payloads=[]
        for name in wanted:
            io.require(WINDOW.fullmatch(name) and name in entries,'Current Nuke window payload required')
            entry=entries[name];io.require(entry['archive']==0x7fff and entry['length']<16*1024**2,
                                        'Inline bounded map payload required')
            io.require(start+entry['offset']+entry['length']<=before.st_size,'Map payload outside archive')
            stream.seek(start+entry['offset']);raw=entry['preload']+stream.read(entry['length'])
            io.require(len(raw)==len(entry['preload'])+entry['length'] and
                       zlib.crc32(raw)&0xffffffff==entry['crc'],'Map payload CRC differs')
            payloads.append(dict(path=name,resource_id=resource_id(name.removesuffix('_c')),
                                 bytes=len(raw),crc32=f"{entry['crc']:08X}",sha256=hashlib.sha256(raw).hexdigest().upper()))
        after=os.fstat(stream.fileno());current=path.stat()
        keys=('st_dev','st_ino','st_size','st_mtime_ns')
        io.require(all(tuple(getattr(x,k) for k in keys)==tuple(getattr(before,k) for k in keys)
                       for x in (after,current)),'Map archive changed while read')
    io.ordinary_path(path,(io.GAME,))
    return dict(path=str(path),bytes=before.st_size,sha256=digest.hexdigest().upper()),payloads


def signature(rows):
    result={}
    for row in rows:
        name=row['field_name'].split('.')[-1]
        if name not in SIGNATURE_FIELDS:continue
        io.require(name not in result or result[name]==row['value'],'Conflicting geometry fields')
        io.require(row['value']!='<absent/default>','Explicit geometry fields required')
        result[name]=row['value']
    io.require(set(result)==set(SIGNATURE_FIELDS),'Complete geometry signature required')
    return result


def match_geometry(value,models):
    matches=[m for m in models if m['geometry']==value]
    io.require(len(matches)==1,'Unique exact current geometry counterpart required')
    return matches[0]


def main():
    from .current_capture_2000939.readonly_pose_2000943_v1 import CLIENT_SHA
    from .port import port_client_static as static

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control',type=Path,required=True)
    parser.add_argument('--reader',type=Path,required=True)
    parser.add_argument('--inspector',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    io.require(not args.out.exists(),'Fresh reference output required')
    io.ordinary_path(args.out.parent,(io.ROOT,io.SCRATCH))
    receipt_ref,receipt=io.document(args.control)
    io.require(receipt['state']=='observations_collected' and receipt['owned_process_closed'] and
               receipt['runtime_unchanged'],'Successful closed genuine control required')
    demo=receipt['recorded_demo'];io.require(io.pin(demo['path'])==demo,'Control recording changed')
    events=json.loads(subprocess.check_output([str(args.inspector),demo['path']],timeout=120))
    creates=[e for e in events if e['kind']=='create' and e['class_name']=='CFuncBrush' and not e['checkpoint']]
    io.require(len(creates)==8,'Eight genuine current window brushes required')
    queries=[dict(tick=e['tick'],entity_id=e['entity'],class_id=e['class_id'],serial=e['serial'],field_paths=[]) for e in creates]
    with tempfile.TemporaryDirectory(prefix='nuke-reference-',dir=io.SCRATCH) as tmp:
        query=Path(tmp)/'query.json';query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
        rows=json.loads(subprocess.check_output([str(args.reader),demo['path'],str(query)],timeout=120))
    map_ref,payloads=map_payloads();models=[]
    for event in creates:
        fields=[r for r in rows if r['entity_id']==event['entity'] and r['serial']==event['serial']]
        ids={r['value'] for r in fields if r['field_name'].split('.')[-1]=='m_hModel' and
             r.get('schema_type')=='CStrongHandle< InfoForResourceTypeCModel >'}
        io.require(len(ids)==1,'One typed model handle required')
        value=next(iter(ids));io.require(value.startswith('U64('),'Typed model handle required')
        matches=[p for p in payloads if p['resource_id']==int(value[4:-1])]
        io.require(len(matches)==1,'Model handle must name one current map payload')
        model=dict(matches[0],geometry=signature(fields),reference_lifetime=event)
        io.require(not any(m['geometry']==model['geometry'] for m in models),'Ambiguous current window geometry')
        models.append(model)
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll');io.require(client['sha256']==CLIENT_SHA,'Exact current native profile required')
    image=static.Image(client['path'],CLIENT_SHA);porter=static.Porter(image,image);vtables={}
    # The live brush uses the network-variable wrapper, whose two skeleton
    # getters return this, rather than the standalone CSkeletonInstance vtable.
    for key,name in [('entity','.?AVC_FuncBrush@@'),
                     ('scene','.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@')]:
        choices=porter.rtti_find(image,'vtable',name,0,0);io.require(len(choices)==1,'Unique named brush/scene vtable required')
        vtables[key]=choices[0]
    result=dict(schema='nuke-window-geometry-reference.v1',producer=io.pin(__file__),control=receipt_ref,
                source_demo=demo,reader=io.pin(args.reader),inspector=io.pin(args.inspector),map=map_ref,
                client_sha256=CLIENT_SHA,vtables=vtables,models=models,native_correction_qualified=False)
    args.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(reference=str(args.out),models=len(models),map_sha256=map_ref['sha256'])))


if __name__=='__main__':main()

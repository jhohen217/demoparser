"""Prepare exact observer identities and named current-client skeleton witnesses."""
import argparse
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_scene_owner_2000943_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .port import port_client_static as static


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--demo',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase observer profile required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    demo=io.pin(args.demo);tools=Toolset()
    raw=subprocess.check_output([str(tools.tool('inspect-entity-events')),str(args.demo)],timeout=120)
    io.require(len(raw)<=16*1024**2,'Bounded entity event inventory required')
    events=json.loads(raw)
    identities={(row['entity'],row['serial']) for row in events if row['kind']=='create' and row['class_name']=='CCSObserverPawn'}
    io.require(1<=len(identities)<=16 and all(0<i<0x4000 and 0<=s<1024 for i,s in identities),
               'One to sixteen exact recorded observer generations required')
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256']==CLIENT_SHA,'Current client required for observer profiles')
    image=static.Image(client['path'],client['sha256']);porter=static.Porter(image,image)
    names=dict(entity='.?AVC_CSObserverPawn@@',scene='.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@')
    tables={}
    for key,name in names.items():
        candidates=porter.rtti_find(image,'vtable',name,0,0)
        io.require(len(candidates)==1,'Unique named primary observer/skeleton vtable required')
        tables[key]=candidates[0]
    schema=static.schema_named(image,'C_BaseEntity')
    fields=[row for row in schema['fields'] if row['name']=='m_fEffects']
    io.require(len(fields)==1 and fields[0]['offset']+4<=schema['size'],'Unique bounded base-entity effects field required')
    result=dict(schema='named-observer-model-probes.2000943.v1',demo=demo,client_sha256=client['sha256'],
                vtables=tables,expected_type=names['entity'],expected_scene_type=names['scene'],
                entities=[dict(index=i,wire_handle=(s<<14)|i) for i,s in sorted(identities)],effects_field=fields[0],
                producer=io.pin(__file__),client=client,toolset=tools.receipt())
    tools.check_unchanged()
    io.require(io.pin(args.demo)==demo and io.pin(client['path'])==client,'Observer profile input changed')
    args.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(profile=io.pin(args.out),observers=len(identities))))
    return 0


if __name__=='__main__':raise SystemExit(main())

"""Bind V_cosf's actual export, both bounded scalar paths and coefficient bytes."""
import argparse
import json
from pathlib import Path
import pefile
from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image,cfg,row,rip_targets
from .tier0_cosf_values_2000947_v1 import cosf
from .source_aim_values_v1 import f32


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    path=io.GAME/'bin/win64/tier0.dll';module=io.pin(path);image=Image(path,'0BCD160DFA72D9F97FBF85095D59BAAD18FCA61F20D840E83A5BD9F7635D5C32')
    image.pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
    export,=[v for v in image.pe.DIRECTORY_ENTRY_EXPORT.symbols if v.name==b'V_cosf']
    ins,external=cfg(image,export.address);io.require(export.address==0x7f50 and len(ins)==1 and external==['0x2e0ea0'],'Exact export forwarding required')
    code,_=cfg(image,0x2e0ea0);witnesses=[dict(rva=hex(export.address),bytes=ins[0].bytes.hex())];data={}
    for i in code:
        witnesses.append(dict(rva=hex(i.address-image.base),bytes=i.bytes.hex()))
        for address in rip_targets(image,i):
            if address==0x3ab28c:continue # Runtime CPU dispatch flag is not a constant.
            data[hex(address)]=image.read(address,16).hex()
    witnesses.extend(dict(rva=address,bytes=raw)for address,raw in data.items())
    args=[]
    for elapsed in range(87):
        t=f32(f32(elapsed)/47.);twice=f32(t+t)
        arg=f32(twice*f32(1.5707963705062866))if t<.5 else f32(f32(1.-f32(twice-1.))*f32(1.5707963705062866))
        left,right=cosf(arg),cosf(arg,fma=True)
        io.require(left==right,'Both CPU paths must match for every supported planted-turn cosine argument')
        args.append(dict(elapsed=elapsed,argument=arg,cosine=left,sse_fma_equal=True))
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase cosine proof required')
    doc=dict(schema='tier0-cosf-profile.2000947.v1',producer=io.pin(__file__),module=module,export_rva=export.address,
        helper_rva=0x2e0ea0,server_iat_rva=0x175c118,instructions=[row(image,i)for i in code],constants=data,witnesses=witnesses,
        primitive=io.pin(Path(cosf.__wrapped__.__code__.co_filename)),discrete_domain=args,all_sse_fma_results_equal=True,
        supported_domain='Only actual47-tick curve arguments for elapsed0..86; no huge-argument/NaN/inf fallback claimed.',
        native_math_or_engine_called=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(profile=io.pin(a.out),discrete_arguments=len(args),cpu_paths_equal=True)))


if __name__=='__main__':main()

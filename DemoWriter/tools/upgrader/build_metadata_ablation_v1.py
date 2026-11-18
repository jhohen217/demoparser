"""Build controlled metadata-only diagnostics, never a format conversion.

Entity/animation/event messages, packet clocks and all other fields remain
byte-identical. Protocol experiments do not claim schema compatibility.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo,read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire,payload
import cramjam


def rewrite(data,*,header_protocol=None,server_protocol=None,dedicated=None):
    io.require(any(v is not None for v in (header_protocol,server_protocol,dedicated)), 'An explicit metadata experiment required')
    for value in (header_protocol,server_protocol):
        io.require(value is None or type(value)is int and 1<=value<1<<20,'Bounded explicit protocol required')
    io.require(dedicated is None or type(dedicated)is int and dedicated in (0,1),'Explicit server role required')
    frames=list(wire.frames(data));out=bytearray(data[:16]);offsets={};changes=[];headers=infos=0
    def edit(blob,tag,value):
        return wire.edit_field(blob,tag,0,lambda _:value) if value is not None else blob
    def packet(stream,frame_changes):
        nonlocal infos
        messages=list(wire.messages(stream));rebuilt=wire.bitarray(endian='little');changed=False
        for typ,body,raw,head in messages:
            target=body
            if typ==40:
                infos+=1;target=edit(edit(body,1,server_protocol),3,dedicated)
                if target!=body:
                    allowed={tag for tag,value in ((1,server_protocol),(3,dedicated)) if value is not None}
                    io.require([(n,w,v)for n,w,v,_ in wire.fields(body)if n not in allowed]==
                               [(n,w,v)for n,w,v,_ in wire.fields(target)if n not in allowed], 'Non-selected ServerInfo field changed')
                    frame_changes.append(dict(message=40,fields=sorted(allowed)))
            if target==body:rebuilt.extend(raw)
            else:
                io.require(len(target)==len(body),'Metadata probe must preserve message byte length')
                bits=wire.bitarray(endian='little');bits.frombytes(target);rebuilt.extend(head);rebuilt.extend(bits);changed=True
        if not changed:return stream
        original=wire.bitarray(endian='little');original.frombytes(stream)
        rebuilt.extend(original[sum(len(m[2])for m in messages):])
        target=rebuilt.tobytes();after=list(wire.messages(target))
        io.require(len(after)==len(messages) and len(target)==len(stream),'Packet message envelope changed')
        io.require(all(a[0]==b[0] and (a[0]==40 or a[2]==b[2])for a,b in zip(messages,after)),
                   'Entity/animation/event or other network message changed')
        return target
    for index,frame in enumerate(frames):
        start,cmd,tick,_,raw=frame;offsets[start]=len(out);kind=cmd&~64;mutations=[];plain=payload(frame);target=plain
        if kind==1:
            headers+=1;target=edit(plain,2,header_protocol)
            if target!=plain:
                io.require([(n,w,v)for n,w,v,_ in wire.fields(plain)if n!=2]==
                           [(n,w,v)for n,w,v,_ in wire.fields(target)if n!=2], 'Non-protocol demo header changed')
                mutations.append(dict(demo_header_fields=[2]))
        elif kind in (7,8,13):
            if kind==13:target=wire.edit_field(plain,2,2,lambda p:wire.edit_field(p,3,2,lambda s:packet(s,mutations)))
            else:target=wire.edit_field(plain,3,2,lambda s:packet(s,mutations))
        if target!=plain:
            encoded=bytes(cramjam.snappy.compress_raw(target))if cmd&64 else target
            raw=wire.encvar(cmd)+wire.encvar(tick)+wire.encvar(len(encoded))+encoded
            changes.append(dict(index=index,label=tick,command=kind,fields=mutations))
        out.extend(raw)
    io.require(headers==1 and infos>=1 and changes,'Unique header,ServerInfo and an actual metadata change required')
    for at in (8,12):
        old=struct.unpack_from('<I',data,at)[0]
        if old:
            io.require(old in offsets,'Source file offset is not a frame boundary')
            struct.pack_into('<I',out,at,offsets[old])
    after=list(wire.frames(out))
    io.require(len(after)==len(frames) and all((a[1],a[2])==(b[1],b[2])for a,b in zip(frames,after)),
               'Frame command/order/label changed')
    io.require(all(struct.unpack_from('<I',out,at)[0]==(offsets[old]if old else 0)
                   for at in (8,12)for old in [struct.unpack_from('<I',data,at)[0]]), 'File offsets did not relocate exactly')
    changed_indices={r['index']for r in changes}
    io.require(all(a[4]==b[4]for i,(a,b)in enumerate(zip(frames,after))if i not in changed_indices),
               'An unrelated raw demo frame changed')
    return bytes(out),dict(frames=len(frames),changed=changes,unchanged_raw_frames=len(frames)-len(changes),
        server_info_messages=infos,all_other_messages_and_fields_exact=True,entity_and_animation_bits_exact=True,
        packet_clocks_exact=True,file_offsets_relocated_exactly=True)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--header-protocol',type=int);p.add_argument('--server-protocol',type=int)
    p.add_argument('--dedicated',type=int,choices=(0,1));args=p.parse_args(argv)
    fresh_directory(args.out);source=pin_demo(args.source);data=read_demo(args.source)
    target,envelope=rewrite(data,header_protocol=args.header_protocol,server_protocol=args.server_protocol,dedicated=args.dedicated)
    args.out.mkdir();dest=args.out/'candidate.dem'
    with dest.open('xb')as stream:stream.write(target)
    io.require(pin_demo(args.source)==source,'Source changed')
    result=dict(schema='metadata-ablation-diagnostic.v1',producer=io.pin(__file__),wire_producer=io.pin(Path(wire.__file__)),
        source=source,candidate=pin_demo(dest),header_protocol=args.header_protocol,server_protocol=args.server_protocol,
        dedicated=args.dedicated,envelope=envelope,diagnostic_only=True,native_pending=True,
        conversion_qualified=False,promoted=False)
    with (args.out/'result.json').open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(candidate=result['candidate'],changes=envelope['changed'])))
    return 0


if __name__=='__main__':raise SystemExit(main())

"""Read actual per-packet NET ticks, independently checking the header origin."""
import mmap
from pathlib import Path

from .external_cs2_upgrader_v1 import wire,payload,one_field


def recorded_server_ticks(path):
    origin=None;result={}
    with Path(path).open('rb') as stream,mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        for frame in wire.frames(data):
            kind=frame[1]&~64
            if kind==1:
                fields={n:v for n,_,v,_ in wire.fields(payload(frame))}
                origin=fields.get(15)
                if type(origin) is not int:raise ValueError('Recorded server origin is absent')
            if kind not in (7,13) or frame[2]<0:continue
            packet=one_field(payload(frame),2) if kind==13 else payload(frame)
            values=[v for m,body,_,_ in wire.messages(one_field(packet,3)) if m==4
                    for n,wt,v,_ in wire.fields(body) if n==1 and wt==0]
            if len(values)!=1 or origin is None or values[0]!=origin+frame[2]:
                raise ValueError('Actual packet NET tick does not agree with the recorded origin')
            if frame[2] in result and result[frame[2]]!=values[0]:
                raise ValueError('Conflicting source packet clocks')
            result[frame[2]]=values[0]
    return result

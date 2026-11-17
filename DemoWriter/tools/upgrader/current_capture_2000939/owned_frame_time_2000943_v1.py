"""Query, set and restore one owned client's frame-time console control."""
import math
import re
from ..current_capture_2000938 import destination_dockcase_v1 as io


def query(send,read):
    send('host_framerate');text=read(.2)
    values=re.findall(r'(?m)^\s*host_framerate\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$',text)
    io.require(len(values)==1 and math.isfinite(float(values[0])),'One numeric host_framerate readback required')
    return float(values[0])


def apply(send,read,value,obligations):
    io.require(type(value)in(int,float)and math.isfinite(value)and .001<=value<=.05,
               'Bounded fixed frame time required')
    original=query(send,read)
    record=dict(name='host_framerate',original=original,requested=value,restored=False)
    obligations.append(record)  # Retain restoration duty even if readback fails.
    send('host_framerate '+format(value,'.12g'));read(.2)
    actual=query(send,read);record['actual']=actual
    io.require(abs(actual-value)<=1e-9,'Fixed frame time was not accepted')


def restore(send,read,obligations):
    for record in reversed(obligations):
        send('host_framerate '+format(record['original'],'.12g'));read(.2)
        actual=query(send,read);record['restored_value']=actual
        record['restored']=actual==record['original']
        io.require(record['restored'],'Owned frame-time control restoration differs')

"""Query, set and restore one owned client's frame-time console control."""
import math
import re
import time
import uuid
from ..current_capture_2000938 import destination_dockcase_v1 as io


def exchange(send,read,commands):
    token=uuid.uuid4().hex
    begin,end='POSE_CVAR_BEGIN_'+token,'POSE_CVAR_END_'+token
    send('echo '+begin)
    for command in commands:send(command)
    send('echo '+end)
    text='';deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        text+=read(.1)
        io.require(len(text)<=256*1024,'Bounded owned console response required')
        first=re.search(r'(?m)^\s*'+begin+r'\s*$',text)
        last=re.search(r'(?m)^\s*'+end+r'\s*$',text)
        if first and last:
            io.require(first.end()<=last.start(),'Ordered console response fences required')
            return text[first.end():last.start()]
    raise ValueError('Missing owned frame-time console acknowledgement')


def query(send,read):
    text=exchange(send,read,['host_framerate'])
    values=re.findall(r'(?m)^\s*host_framerate\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$',text)
    io.require(len(values)==1 and math.isfinite(float(values[0])),'One numeric host_framerate readback required')
    return float(values[0])


def apply(send,read,value,obligations):
    io.require(type(value)in(int,float)and math.isfinite(value)and .001<=value<=.05,
               'Bounded fixed frame time required')
    original=query(send,read)
    record=dict(name='host_framerate',original=original,requested=value,restored=False)
    obligations.append(record)  # Retain restoration duty even if readback fails.
    exchange(send,read,['host_framerate '+format(value,'.12g')])
    actual=query(send,read);record['actual']=actual
    io.require(abs(actual-value)<=1e-9,'Fixed frame time was not accepted')


def restore(send,read,obligations):
    for record in reversed(obligations):
        exchange(send,read,['host_framerate '+format(record['original'],'.12g')])
        actual=query(send,read);record['restored_value']=actual
        record['restored']=actual==record['original']
        io.require(record['restored'],'Owned frame-time control restoration differs')

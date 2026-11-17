"""Read back and restore an optional frame cap on an owned native test client."""
import math
import re
from .owned_frame_time_2000943_v1 import exchange
from ..current_capture_2000938 import destination_dockcase_v1 as io


def query(send,read,*,replies=None):
    text=exchange(send,read,['fps_max'])
    if replies is not None:replies.append(text[-4096:])
    values=re.findall(r'(?m)^\s*fps_max\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$',text)
    io.require(len(values)==1 and math.isfinite(float(values[0])),'One numeric fps_max readback required')
    return float(values[0])


def apply(send,read,value,obligations,*,restore_original=None):
    io.require(type(value)is int and 30<=value<=300,'Bounded integer owned FPS limit required')
    io.require(restore_original is None or type(restore_original)in(int,float)and
               math.isfinite(restore_original)and 0<=restore_original<=10000,'Bounded recorded FPS original required')
    observed=query(send,read)
    record=dict(name='fps_max',original=observed if restore_original is None else restore_original,
                observed_before=observed,requested=value,restored=False)
    obligations.append(record)
    exchange(send,read,['fps_max '+str(value)])
    record['actual']=query(send,read)
    io.require(record['actual']==value,'Owned FPS limit was not accepted')


def restore(send,read,obligations):
    for record in reversed(obligations):
        record['restoration_readbacks']=[]
        record['restoration_replies']=[]
        for attempt in range(6):
            setter=exchange(send,read,['fps_max '+format(record['original'],'.12g')])
            record['restoration_replies'].append(setter[-4096:])
            record['restored_value']=query(send,read,replies=record['restoration_replies'])
            record['restoration_readbacks'].append(record['restored_value'])
            record['restored']=record['restored_value']==record['original']
            if record['restored']:break
            read(.1)
        io.require(record['restored'],'Owned FPS limit restoration differs')

"""Observe or temporarily select the shipped demo-prediction console mode."""
import re

from .owned_frame_time_2000943_v1 import exchange
from ..current_capture_2000938 import destination_dockcase_v1 as io


def parse(text):
    values=re.findall(r'(?m)^\s*cl_demo_predict\s*=\s*([012])\s*$',text)
    io.require(len(values)==1,'One exact supported cl_demo_predict readback required')
    return int(values[0])


class Control:
    def __init__(self,value=None):
        io.require(value is None or type(value)is int and value in(0,1,2),'Shipped prediction mode required')
        self.value=value

    def query(self,send,read,record):
        reply=exchange(send,read,['cl_demo_predict']);record.setdefault('readbacks',[]).append(reply[-4096:])
        return parse(reply)

    def apply(self,send,read,record):
        original=self.query(send,read,record)
        record.update(name='cl_demo_predict',original=original,requested=self.value,attempted=False,restored=False)
        if self.value is not None:
            record['attempted']=True
            exchange(send,read,['cl_demo_predict '+str(self.value)])
        actual=self.query(send,read,record);record['actual']=actual
        io.require(actual==(original if self.value is None else self.value),'Prediction mode was not accepted')

    def restore(self,send,read,record):
        if 'original'not in record:return
        if record['attempted']:
            exchange(send,read,['cl_demo_predict '+str(record['original'])])
        actual=self.query(send,read,record);record['restored_value']=actual;record['restored']=actual==record['original']
        io.require(record['restored'],'Original demo-prediction mode restoration differs')

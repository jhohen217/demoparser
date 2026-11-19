"""Lossless sparse packet states, including signed zero inside vectors."""
import hashlib
import json

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

class States:
    def __init__(self):
        self.records=[];self.previous={};self.last=None;self.digest=hashlib.sha256();self.samples=0
    def observe(self,label,server_tick,values):
        if type(label)is not int or type(server_tick)is not int or self.last is not None and label<=self.last:
            raise ValueError('Strictly ordered explicit packet/server ticks required')
        if self.last is not None and set(values)!=set(self.previous):raise ValueError('Fixed explicit field set required')
        encoded={k:canonical(v)for k,v in values.items()}
        delta={k:json.loads(encoded[k])for k in values if k not in self.previous or encoded[k]!=self.previous[k]}
        if delta:self.records.append(dict(label=label,values=delta))
        self.digest.update(canonical([label,server_tick,values])+b'\n');self.samples+=1
        self.previous=encoded;self.last=label

def expand(records,clocks):
    at=0;values={};last=None
    for label,server_tick in clocks:
        if last is not None and label<=last:raise ValueError('Ordered packet labels required')
        if at<len(records)and records[at]['label']<label:raise ValueError('A delta has no recorded packet')
        if at<len(records)and records[at]['label']==label:
            values.update(records[at]['values']);at+=1
        if not values:raise ValueError('Source history has no explicit initial state')
        yield label,server_tick,json.loads(canonical(values))
        last=label
    if at!=len(records):raise ValueError('Unconsumed source state delta')

def verify(records,clocks,expected_digest,expected_samples):
    digest=hashlib.sha256();count=0
    for label,tick,values in expand(records,clocks):digest.update(canonical([label,tick,values])+b'\n');count+=1
    if count!=expected_samples or digest.hexdigest().upper()!=expected_digest:raise ValueError('Sparse source history round trip differs')
    return count

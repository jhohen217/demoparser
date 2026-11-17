"""Lossless sparse storage for source timing signals, never animation recipes."""
import hashlib
import json
import math


def canonical_sample(tick,handle,pawn,weapon):
    return json.dumps([tick,handle,pawn,weapon],sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'


def changed(value,old):
    return (type(value) is not type(old) or value!=old or
        isinstance(value,float) and math.copysign(1,value)!=math.copysign(1,old))


def delta(current,old):
    return {k:v for k,v in current.items() if k not in old or changed(v,old[k])}


class SignalDeltas:
    def __init__(self):
        self.records=[];self.handle=None;self.pawn={};self.weapon=None
        self.last_tick=None;self.digest=hashlib.sha256();self.samples=0

    def observe(self,tick,handle,pawn,weapon):
        if type(tick) is not int or tick<0 or self.last_tick is not None and tick<=self.last_tick:
            raise ValueError('Strictly ordered source observations required')
        row=dict(tick=tick);pd=delta(pawn,self.pawn);pr=sorted(set(self.pawn)-set(pawn))
        if pd:row['pawn']=pd
        if pr:row['pawn_removed']=pr
        if self.last_tick is None or handle!=self.handle:
            row.update(handle=handle,weapon_reset=True,weapon=None if weapon is None else dict(weapon))
        elif weapon is None:
            if self.weapon is not None:row.update(weapon_reset=True,weapon=None)
        elif self.weapon is None:row.update(weapon_reset=True,weapon=weapon)
        else:
            wd=delta(weapon,self.weapon);wr=sorted(set(self.weapon)-set(weapon))
            if wd:row['weapon']=wd
            if wr:row['weapon_removed']=wr
        if len(row)>1:self.records.append(row)
        self.digest.update(canonical_sample(tick,handle,pawn,weapon));self.samples+=1
        self.last_tick,self.handle=tick,handle;self.pawn=dict(pawn)
        self.weapon=None if weapon is None else dict(weapon)
        return row if len(row)>1 else None


def expand_signals(records,ticks):
    at=0;handle=None;pawn={};weapon=None;last=None
    if any(records[i]['tick']>=records[i+1]['tick'] for i in range(len(records)-1)):
        raise ValueError('Source delta records are not strictly ordered')
    for tick in ticks:
        if last is not None and tick<=last:raise ValueError('Ordered source sample labels required')
        while at<len(records) and records[at]['tick']<=tick:
            row=records[at]
            if row['tick']!=tick:raise ValueError('A source delta has no corresponding observed packet')
            pawn.update(row.get('pawn',{}))
            for key in row.get('pawn_removed',[]):pawn.pop(key)
            if 'handle' in row:handle=row['handle']
            if row.get('weapon_reset'):weapon=None if row['weapon'] is None else dict(row['weapon'])
            elif row.get('weapon'):
                if weapon is None:raise ValueError('Weapon delta has no generation seed')
                weapon.update(row['weapon'])
            for key in row.get('weapon_removed',[]):weapon.pop(key)
            at+=1
        if handle is None:raise ValueError('Source timeline has no opening observation')
        yield dict(tick=tick,handle=handle,pawn=dict(pawn),weapon=None if weapon is None else dict(weapon))
        last=tick
    if at!=len(records):raise ValueError('Unconsumed source delta records')

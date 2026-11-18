"""Stream non-target entity value/wire-bit digests without raw field dumps."""
import collections
import hashlib
import json
import subprocess
import threading


def allowed(key,pawn,first,last):
    tick,entity,_,path=key
    return entity==pawn and first<=tick<=last and (path==(9,35)or path[:2]==(9,33))


def digest_lines(lines,*,pawn=None,first=None,last=None,targets=None):
    scopes=tuple(targets)if targets is not None else ((pawn,first,last),)
    if not scopes or any(len(s)!=3 or any(type(v)is not int for v in s)or not 0<s[0]<0x4000 or not 0<=s[1]<=s[2]for s in scopes):
        raise ValueError('Explicit bounded pawn/time mutation scopes required')
    digest=hashlib.sha256();tick=None;block=collections.defaultdict(list);writes=keys=blocks=0
    def flush():
        nonlocal writes,keys,blocks
        if tick is None:return
        for key,values in sorted(block.items()):
            digest.update(json.dumps([key,values],separators=(',',':')).encode('utf8'))
            digest.update(b'\n');keys+=1;writes+=len(values)
        blocks+=1;block.clear()
    for line in lines:
        if len(line)>8*1024**2:raise ValueError('Unbounded field line')
        line=line.strip()
        if line.startswith('tick '):
            current=int(line.split()[1])
            if current!=tick:flush();tick=current
        elif line.startswith('entity ')and' bits 'in line:
            if tick is None:raise ValueError('Field without packet tick')
            _,entity,tail=line.split(None,2);head,tail=tail.rsplit(' path ',1)
            path,bits=tail.split(' bits ',1);name,value=head.split(None,1)
            key=(tick,int(entity),name,tuple(json.loads(path)))
            if not any(allowed(key,*scope)for scope in scopes):block[key].append((value.strip(),bits.strip()))
    flush()
    if not writes:raise ValueError('No non-target fields audited')
    return dict(sha256=digest.hexdigest().upper(),field_keys=keys,field_writes=writes,packet_tick_blocks=blocks)


def audit(reader,demo,error_path,*,pawn=None,first=None,last,targets=None):
    command=[str(reader),'fields','--entity=-1','--from','0','--to',str(last),'--raw',str(demo)]
    expired=threading.Event()
    with error_path.open('wb')as errors:
        process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=errors,text=True,encoding='utf8')
        def expire():
            expired.set()
            if process.poll()is None:process.kill()
        timer=threading.Timer(180,expire);timer.daemon=True;timer.start()
        try:
            result=digest_lines(process.stdout,pawn=pawn,first=first,last=last,targets=targets)
            code=process.wait()
            if expired.is_set()or code:raise ValueError('Owned streamed field audit failed')
            return result
        finally:
            timer.cancel()
            if process.poll()is None:process.kill()
            process.wait();process.stdout.close()

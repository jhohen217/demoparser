"""One passive paired-stream arm, one ordinary step, bounded disarm/flush.

Called only inside the new fresh-owned V4 pose routine. This module is inert on
import; the current original recorder and original command behavior are intact.
"""
import json,time
from pathlib import Path
from owned_context_pose_helper_14188_v1 import append_observers,verify_static,require,sha,CLIENT_SHA,PINS,SOURCE_ROOT
from audit_context_pose_14188_v1 import marker_pair,rows,MAX_FILE

def read_tail(path,offset):
    if not path.exists():return b''
    require(path.is_file() and not path.is_symlink() and not path.stat().st_file_attributes&0x400,'Observer output reparse blocked')
    size=path.stat().st_size;require(offset<=size<=offset+MAX_FILE,'Observer output changed/truncated/oversized')
    with path.open('rb') as f:f.seek(offset);return f.read(MAX_FILE+1)
def complete(raw):return raw[:raw.rfind(b'\n')+1] if b'\n' in raw else b''
def start(raw):
    data=complete(raw)
    if not data:return b''
    first=data.splitlines(keepends=True)[0];r=json.loads(first);require(r.get('kind')=='capture_start','First fresh observer row is not start');return first
def ended(raw,cid):
    data=complete(raw)
    return bool(data) and any(x.get('kind')=='capture_end' and x.get('capture_id')==cid for x in rows(data))
def capture(helper,session,before,endpoint,index,out,step,*,poll=time.sleep,monotonic=time.monotonic):
    verify_static();require(type(endpoint) is int and endpoint>0 and index in (143,298),'Only bounded selected control endpoints')
    actors=[r for r in before['after']['player_pawns'] if r['pawn']['index']==index];require(len(actors)==1,'Selected actor absent/duplicate')
    h=actors[0]['pawn']['handle'];helper.tick_config(1,h) # frozen exact fullhandle guard
    clocks=before['raw_clock_bracket'];native=clocks[0]['client_tick'];require(all({k:v for k,v in x.items() if k!='client_frame'}=={k:v for k,v in clocks[0].items() if k!='client_frame'} for x in clocks),'Arm cursor unstable')
    require(type(native) is int and native>0,'Positive native cursor required')
    config=append_observers(helper.tick_config(native+1,h));paths=[helper.HOOK_OUTPUT,helper.RECIPE_IMPORT_OUTPUT]
    offsets=[p.stat().st_size if p.exists() else 0 for p in paths]
    out=Path(out);require(out.is_dir(),'Fresh parent output required')
    meta=out/f'context-{index}-{endpoint}-arm.json';require(not meta.exists(),'Observer attempt already exists')
    record={'target_full_handle':h,'source_pawn':index,'public_endpoint':endpoint,'native_start':native,'native_cutoff':native+1,'config':config,'config_sha256':__import__('hashlib').sha256(config.encode()).hexdigest().upper(),'offsets':offsets,'source_pins':{str(SOURCE_ROOT/n):h for n,h in PINS.items()},'client_sha256':CLIENT_SHA,'renderer_rva':'0xac1560','original_forwarding_semantics_unchanged':True,'images':0}
    with meta.open('x') as f:json.dump(record,f,indent=2)
    deadline=monotonic()+30;armed=False;cid=None;starts=None;disarmed=False
    try:
        session.assert_owned();helper.write_config(session,config);armed=True
        while monotonic()<deadline:
            session.assert_owned();data=[read_tail(p,o) for p,o in zip(paths,offsets)];starts=[start(x) for x in data]
            if all(starts):cid=marker_pair(*starts,h);break
            poll(.025)
        require(cid is not None,'Paired marker timeout BEFORE ordinary step')
        # Save markers before dispatch. No repeat step or corrective seek.
        for label,raw in zip(('pose','import'),starts):
            with (out/f'context-{index}-{endpoint}-{label}-start.jsonl').open('xb') as f:f.write(raw)
        session.assert_owned();record['ordinary_step']=step(endpoint);session.assert_owned()
        helper.write_config(session,helper.SAFE_CONFIG);disarmed=True
        while monotonic()<deadline:
            session.assert_owned();data=[read_tail(p,o) for p,o in zip(paths,offsets)]
            if all(ended(x,cid) for x in data):break
            poll(.025)
        require(all(ended(x,cid) for x in data),'Paired footer timeout')
        # Preserve raw streams before any semantic audit can reject them.
        for label,raw in zip(('pose','import'),data):
            dest=out/f'context-{index}-{endpoint}-{label}.jsonl'
            with dest.open('xb') as f:f.write(raw)
            record[label]={'path':str(dest),'sha256':sha(dest)}
        record['capture_id']=cid
        return {'record':record,'pose_raw':data[0],'side_raw':data[1],'start_pose':starts[0],'start_side':starts[1]}
    except BaseException as ex:
        record['failure']={'type':type(ex).__name__,'message':str(ex)}
        raise
    finally:
        if armed and not disarmed:
            session.assert_owned();helper.write_config(session,helper.SAFE_CONFIG);disarmed=True
        record['disarmed']=disarmed
        for label,p,o in zip(('pose','import'),paths,offsets):
            dest=out/f'context-{index}-{endpoint}-{label}-attempt.jsonl'
            raw=read_tail(p,o)
            if raw and not dest.exists():
                with dest.open('xb') as f:f.write(raw)
        with (out/f'context-{index}-{endpoint}-result.json').open('x') as f:json.dump(record,f,indent=2)

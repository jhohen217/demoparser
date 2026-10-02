"""Identity-only engine-pause and exact two-pass contract for diagnostic names.

The caller supplies an already-owned Reader and original qualified context
reader. This module opens/closes no process and derives no public demo tick.
It keeps integer client-tick drift as raw evidence and reports whether the
frozen strict cursor equality predicate would have rejected it.
"""
import importlib.util, math, struct, sys, time
from pathlib import Path

sys.dont_write_bytecode=True
RAW=Path(__file__).with_name('read_owned_pause_client_clock_14188_v1.py')
RAW_SHA='7301A5E23B897C111A6493E090671013C3A637A2578C968DF8EA1D50E1E5D736'
ROOT=Path(__file__).resolve().parents[2]
TRANSIENT_AUDIT=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/client-tick44-transient-write-independent-audit-v1.json'
TRANSIENT_AUDIT_SHA='BD48E90FE53432473373144CD510878AD88DE7DF9F0AA2A028AC477E20A2EED6'
GHIDRA_PROOF=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/client-tick44-save-restore-ghidra-v1.json'
GHIDRA_PROOF_SHA='FA61017D5933E2466EF8343F197655AC6A5D328F6E786E5C577628AE26BB694D'
CLIENT_IMAGE=ROOT/'reports/build-transition-14188-20261001/inputs/client_9ddf30d68b8ef666.dll'
CLIENT_IMAGE_SHA='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
import hashlib
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def require(ok,message):
    if not ok:raise ValueError(message)
require(sha(RAW)==RAW_SHA,'Pinned engine/client clock API changed')
spec=importlib.util.spec_from_file_location('engine_pause_two_pass_raw_api',RAW)
raw=importlib.util.module_from_spec(spec);sys.modules[spec.name]=raw;spec.loader.exec_module(raw)

def verify():
    require(sha(RAW)==RAW_SHA,'Pinned engine/client clock API changed')
    for path,digest in ((TRANSIENT_AUDIT,TRANSIENT_AUDIT_SHA),(GHIDRA_PROOF,GHIDRA_PROOF_SHA),(CLIENT_IMAGE,CLIENT_IMAGE_SHA)):
        require(path.is_file() and sha(path)==digest,'Pinned current +0x44 save/restore evidence changed: '+str(path))
    audit=raw.safe.json_copy(__import__('json').loads(TRANSIENT_AUDIT.read_text(encoding='utf-8')),[0])
    require(audit.get('binary',{}).get('sha256')==CLIENT_IMAGE_SHA and audit.get('function')=='FUN_180A726C0'
            and audit.get('actual14_failure_sidecar',{}).get('client_tick_before')==115177
            and audit.get('actual14_failure_sidecar',{}).get('client_tick_after')==115178,
            'Pinned current client tick save/restore evidence fields differ')
    return {**raw.verify(),str(TRANSIENT_AUDIT):TRANSIENT_AUDIT_SHA,
            str(GHIDRA_PROOF):GHIDRA_PROOF_SHA,str(CLIENT_IMAGE):CLIENT_IMAGE_SHA,
            str(Path(__file__)):sha(__file__)}

def copy(value):return raw.safe.json_copy(value,[0])

def validate_context(context,client,engine):
    require(all(type(base) is int and 0<base<=0x7fffffffffff and base%8==0 for base in (client,engine)),
            'Current module bases invalid')
    require(type(context) is dict and all(k in context for k in ('owner','modules')),
            'Exact owner/modules context required')
    owner=context['owner'];modules=context['modules']
    require(type(owner) is dict and type(owner.get('created_utc_ticks')) is int and owner['created_utc_ticks']>0
            and type(owner.get('owner_token')) is str and owner['owner_token'].startswith('n14185_owner_'),
            'Exact birth/token context required')
    if 'executable' in context:
        exe=context['executable']
        require(type(exe) is dict and exe.get('path')==str(raw.world.owned.EXE.resolve())
                and exe.get('sha256')==raw.world.owned.EXE_SHA,'Pinned executable context required')
    require(type(modules) is dict and set(modules)=={'client.dll','engine2.dll'},'Exact current modules context required')
    for name,base,path in [('client.dll',client,raw.world.owned.GAME/'csgo/bin/win64/client.dll'),
                           ('engine2.dll',engine,raw.world.owned.GAME/'bin/win64/engine2.dll')]:
        row=modules[name]
        require(type(row) is list and len(row)==2 and row[0]==base and Path(row[1]).resolve()==path.resolve(),
                'Exact loaded module base/path context required')

def paused_engine(state):
    p=state['playerFields'];b=state['playbackFields']
    predicate=raw.pause.classify_pause_predicate(p)
    require(state['qualifiedPauseControllerPredicate']==predicate and predicate['predicateMet'] is True,
            'Qualified engine pause predicate absent or differs from recomputed fields')
    require(p['pause_mode_byte']==1 and p['pause_request_byte']==1 and p['pending_target_i32']==-1
            and p['resume_timer_f32']==0.0 and b['clock_advance_gate_byte']==0,
            'Engine resumed/seeking or not explicitly pause-requested')

def validate_observations(rows):
    """Replay identity guards; retain the original strict cursor outcome separately."""
    require(type(rows) is list and len(rows)==3,'Exactly three engine-pause observations required')
    expected=rows[0]['context'];modules=expected['modules']
    client,engine=modules['client.dll'][0],modules['engine2.dll'][0]
    validate_context(expected,client,engine)
    clocks=[];times=[]
    for row in rows:
        validate_context(row['context'],client,engine)
        require(row['context']==expected,'Owned context changed during two-pass collection')
        require(row['client']==row['client_after'],'Stored client alias differs from raw sample')
        state=row['engine'];paused_engine(state)
        require(state['playerObject']==hex(engine+raw.pause.RVA['player_object'])
                and state['playerVtable']==hex(engine+raw.pause.RVA['player_vtable'])
                and state['vtableTargets']=={hex(slot):hex(engine+target) for slot,target in raw.pause.VTABLE_SLOTS.items()},
                'Stored engine identity/vtable targets differ from static proof')
        pointer=int(state['playbackObject'],0)
        require(0<pointer<=0x7fffffffffff and pointer%8==0,'Stored playback pointer invalid')
        for key,fields in [('playerFields',raw.pause.PLAYER_FIELDS),('playbackFields',raw.pause.PLAYBACK_FIELDS)]:
            values=state[key];require(set(values)==set(fields),'Stored engine field set differs')
            for name,(_,kind) in fields.items():
                value=values[name]
                require((kind=='f32' and type(value) is float and math.isfinite(value)) or
                        (kind!='f32' and type(value) is int),'Stored engine field type differs')
                if kind=='f32':require(struct.unpack('<f',struct.pack('<f',value))[0]==value,'Stored engine float32 value differs')
                else:
                    low,high={'u8':(0,255),'i32':(-2147483648,2147483647),'u32':(0,4294967295)}[kind]
                    require(low<=value<=high,'Stored engine integer outside typed bounds')
        require(state==rows[0]['engine'],'Engine tick/fraction/status changed across collection')
        chronology=row['chronology_ns']
        require(type(chronology) is dict and list(chronology)==['context_started','client_before_started','engine_snapshot_started','client_after_started','ended'],
                'Stored chronology shape differs')
        require(all(type(t) is int and t>=0 for t in chronology.values()),'Stored chronology invalid')
        times.extend(chronology.values())
        for clock in (row['client_before'],row['client_after']):
            require(type(clock['pointer']) is int and 0<clock['pointer']<=0x7fffffffffff and clock['pointer']%8==0
                    and type(clock['client_tick']) is int and -2147483648<=clock['client_tick']<=2147483647
                    and type(clock['client_frame']) is int and -2147483648<=clock['client_frame']<=2147483647
                    and type(clock['client_time']) is float and math.isfinite(clock['client_time']),
                    'Client clock values invalid')
            require(struct.pack('<f',clock['client_time']).hex()==clock['client_time_f32_hex'],
                    'Stored finite float32 clock bits differ')
            require(struct.unpack('<f',bytes.fromhex(clock['client_time_f32_hex']))[0]==clock['client_time'],
                    'Stored client time is not the exact decoded float32')
            clocks.append(clock)
    require(times==sorted(times),'Observation chronology regressed')
    require(all(c['pointer']==clocks[0]['pointer'] for c in clocks),
            'Client clock pointer changed across collection')
    frames=[c['client_frame'] for c in clocks]
    require(frames==sorted(frames),'Client frame regressed')
    strict=lambda c:(c['pointer'],c['client_time_f32_hex'],c['client_tick'])
    equality_differences=[]
    if len({c['pointer'] for c in clocks})!=1:equality_differences.append('client_pointer_changed')
    if len({c['client_time_f32_hex'] for c in clocks})!=1:equality_differences.append('client_time_float32_changed')
    if len({c['client_tick'] for c in clocks})!=1:equality_differences.append('client_integer_tick_changed')
    strict_equal=all(strict(c)==strict(clocks[0]) for c in clocks)
    # The frozen strict collector throws on pointer/integer-tick drift. A
    # CurTime difference makes its equality diagnostic false but is not itself
    # a rejection condition in that collector.
    rejected=[]
    if 'client_pointer_changed' in equality_differences:rejected.append('client_pointer_changed')
    if 'client_integer_tick_changed' in equality_differences:rejected.append('client_integer_tick_changed')
    return {'engine_pause_qualified':True,'client_pointer_stable':True,
        'client_integer_ticks_raw':[c['client_tick'] for c in clocks],
        'client_time_f32_bits_raw':[c['client_time_f32_hex'] for c in clocks],
        'client_frames_raw':[c['client_frame'] for c in clocks],
        'strict_client_cursor_equal':strict_equal,
        'original_strict_guard_would_reject':bool(rejected),
        'original_strict_rejection_reasons':rejected,
        'strict_equality_difference_fields':equality_differences,
        'public_demo_tick':None}


# Observed flipping between two reads of a paused 14188 game: 0x8000 and 0x10000 (the lineage's
# qualify_native_eflags_refresh proof covers these) and 0x1000 (seen once in the 6B61 held-145 failure).
# Treated as client dirty-transform bookkeeping by analogy with the Source SDK flag names; NOT proven
# for 14188. Raw values are always retained in the result and every other bit stays strict.
VOLATILE_EFLAGS_MASK=0x19000
def _eflags_diffs(a,b,path=''):
    """Every entity_eflags_raw_u32 difference between two collected states (raw values kept)."""
    out=[]
    if isinstance(a,dict) and isinstance(b,dict):
        for k in sorted(set(a)|set(b),key=str):
            if k in a and k in b: out.extend(_eflags_diffs(a[k],b[k],path+'/'+str(k)))
    elif isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
        for i,(x,y) in enumerate(zip(a,b)): out.extend(_eflags_diffs(x,y,path+'['+str(i)+']'))
    return out
def _eflags_masked(x):
    if isinstance(x,dict):
        return {k:((v&~VOLATILE_EFLAGS_MASK) if k=='entity_eflags_raw_u32' and type(v) is int and not isinstance(v,bool) else _eflags_masked(v)) for k,v in x.items()}
    if isinstance(x,list): return [_eflags_masked(v) for v in x]
    return x
def eflags_differences(first,second):
    diffs=[]
    def walk(a,b,path):
        if isinstance(a,dict) and isinstance(b,dict):
            for k in a:
                if k in b: walk(a[k],b[k],path+'/'+str(k))
        elif isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
            for i,(x,y) in enumerate(zip(a,b)): walk(x,y,path+'['+str(i)+']')
        elif path.endswith('/entity_eflags_raw_u32') and a!=b: diffs.append({'path':path,'first':a,'second':b})
    walk(first,second,'')
    return diffs
def equal_modulo_volatile_eflags(first,second):
    """Equal except entity_eflags_raw_u32 bits 0x1000/0x8000/0x10000 (client dirty-transform bookkeeping,
    which flips between reads of a paused game). Every other field, and every other eflags bit, must match."""
    for d in eflags_differences(first,second):
        if type(d['first']) is not int or type(d['second']) is not int or ((d['first']^d['second'])&~VOLATILE_EFLAGS_MASK)!=0:
            return False
    return _eflags_masked(first)==_eflags_masked(second)

def collect_two_pass(reader,client_base,engine2_base,collector,context_reader,expected_context):
    """Context callback must use original owner/executable/loaded-module guards.

    Collector runs exactly twice. Errors retain already-read evidence as an
    exception attribute, then propagate unchanged; the caller owns cleanup.
    """
    pins=verify();expected=copy(expected_context)
    validate_context(expected,client_base,engine2_base)
    observations=[];first=second=None;start=time.monotonic_ns()
    def bracket(label):
        chronology={'context_started':time.monotonic_ns()-start}
        context=copy(context_reader())
        row={'label':label,'context':context,'chronology_ns':chronology}
        observations.append(row)
        validate_context(context,client_base,engine2_base)
        require(context==expected,'Owned context changed during two-pass collection')
        chronology['client_before_started']=time.monotonic_ns()-start
        before=raw.clock(reader,client_base)
        row['client_before']=before
        chronology['engine_snapshot_started']=time.monotonic_ns()-start
        state=raw.pause.read_snapshot(raw.MemoryAPI(reader),engine2_base)
        row['engine']=state
        chronology['client_after_started']=time.monotonic_ns()-start
        after=raw.clock(reader,client_base)
        row['client_after']=after;row['client']=after
        chronology['ended']=time.monotonic_ns()-start
        paused_engine(state)
        require(before['pointer']==after['pointer'],
                'Client clock pointer changed within engine bracket')
        for clock in (before,after):
            require(type(clock['pointer']) is int and clock['pointer']>0 and type(clock['client_tick']) is int
                    and type(clock['client_frame']) is int and type(clock['client_time']) is float
                    and math.isfinite(clock['client_time']),'Client clock values invalid')
        if len(observations)>1:
            base=observations[0]
            require(raw.pause.same_indirection_identity(base['engine'],state),'Engine identity changed across collection')
            require(state==base['engine'],'Engine tick/fraction/status changed across collection')
            require(before['pointer']==base['client_before']['pointer'],
                    'Client clock pointer changed across collection')
        frames=[c['client_frame'] for r in observations for c in (r['client_before'],r['client_after'])]
        require(frames==sorted(frames),'Client frame regressed')
    try:
        bracket('before');first=copy(collector())
        bracket('between');second=copy(collector())
        bracket('after')
        require(equal_modulo_volatile_eflags(first,second),'Two-pass collected state changed')
        volatile=eflags_differences(first,second)
        require(all(sha(p)==pin for p,pin in pins.items()),'Qualified pause/context source changed')
        strict=validate_observations(observations)
        return {'schema':'qualified-engine-pause-two-pass-identity-diagnostic.14188.v3-volatile-eflags',
            'source_pins':pins,'before':first,'after':second,'two_pass_equal':True,'volatile_eflags_mask':VOLATILE_EFLAGS_MASK,'volatile_eflags_differences':volatile,
            'observations':observations,**strict,
            'client_time_scope':'Finite sampled float32 time observations retained raw; tick/time equality is a diagnostic only',
            'sampled_state_equal':True,'entity_identity_equal':True,'public_demo_tick':None,
            'native_function_calls':0,'process_memory_writes':0,
            'acceptance':False,'diagnostic_only':True,'callback_phase_proven':False,
            'pose_or_visibility_accepted':False,'additional_collector_passes':0,'reader_cleanup_owner':'caller'}
    except Exception as error:
        try:error.engine_pause_two_pass_evidence={'observations':observations,'first':first,'second':second,
                'acceptance':False,'measurement_unadmitted':True,'source_pins':pins}
        except Exception:pass
        raise

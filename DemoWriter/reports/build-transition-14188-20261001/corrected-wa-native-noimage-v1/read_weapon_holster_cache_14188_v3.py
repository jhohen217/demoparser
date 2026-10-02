"""Two-pass raw holster-cache observation under a freshly qualified engine pause.

The parent handle word is retained as opaque bytes. This reader does not call
engine functions, mutate process memory, infer a transform, or claim visibility.
"""
from __future__ import annotations
import hashlib, importlib.util, json, math, struct, sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
CLIENT_SHA='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
PROOF=HERE.parent/'current14188-awp-holster-static-root-v1.json'
PROOF_SHA='64AC9DF0331B881C3C0F0D3EBAE6DE0BFAA07DEF8C92C4643E9BB71E252C9CB0'
ENGINE_PAUSE=ROOT/'tools/weapon_zoo/engine_pause_two_pass_14188_v2.py'
ENGINE_PAUSE_SHA='49BD823E51A9E3C93DEC435E51E194F84DC29B3533CB7B29D1F024B40FFD12B9'

def require(ok,message):
    if not ok: raise ValueError(message)
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
pause=load(ENGINE_PAUSE,'holster_cache_v3_identity_diagnostic')

def verify():
    require(sha(PROOF)==PROOF_SHA,'Current holster static proof changed')
    proof=json.loads(PROOF.read_text(encoding='utf-8'))
    require(proof['client_sha256']==CLIENT_SHA and proof['program']=='client_9ddf30d68b8ef666.dll','Wrong static client/program')
    require(sha(ENGINE_PAUSE)==ENGINE_PAUSE_SHA,'Qualified engine-pause helper changed')
    return {str(Path(PROOF)):PROOF_SHA,str(Path(ENGINE_PAUSE)):ENGINE_PAUSE_SHA,
            **pause.verify(),str(Path(__file__)):sha(__file__)}

def _state(raw,item,context_before,context_after):
    require(type(raw) is bytes,'Cache read did not return bytes')
    out={'identity':item,'status':'observed' if len(raw)==0x41 else 'read_unavailable',
         'raw_hex':raw.hex(),'raw_length':len(raw),'weapon_offset':'0x1b80',
         'context_before':context_before,'context_after':context_after,
         'excluded_from_stable_admission':True,'native_calls_or_writes':False,'GPU_visibility':'unproven'}
    if len(raw)!=0x41: return out
    floats=list(struct.unpack_from('<8f',raw,0x20))
    finite=all(math.isfinite(f) for f in floats)
    out.update(weapon_pointer_raw=hex(struct.unpack_from('<Q',raw,0)[0]),enabled_byte_raw=raw[8],
        # Deliberately opaque: this cached word is not resolved or assigned semantics.
        cached_parent_full_handle_raw=struct.unpack_from('<I',raw,0xc)[0],
        cached_parent_semantics='opaque raw cache word; no handle resolution or parent claim',
        weapon_bone_index_raw=struct.unpack_from('<i',raw,0x10)[0],attachment_index_raw=struct.unpack_from('<i',raw,0x14)[0],
        transform_32bytes_hex=raw[0x20:0x40].hex(),transform_float_words=floats if finite else None,
        transform_float_words_finite=finite,attachment_byte_raw=raw[0x40],
        transform_format='32-byte native cache; not interpreted as a matrix or attachment ordinal')
    return out

def snapshot(reader,item,identity_at_index,context_reader,expected_context,*,client_base,engine2_base,
             admitted_client_sha256,ancestry_names):
    """Read exactly twice, with fresh typed identity/presentation context around each read.

    `context_reader` must freshly read owner/modules/entity-system plus the
    current weapon identity and typed world-row owner/scene-parent context.
    Its return value must be JSON-shaped and equal `expected_context` at every
    bracket; callers must not use a cached constant as a re-read.
    """
    require(admitted_client_sha256==CLIENT_SHA,'Wrong admitted client')
    require(type(item) is dict and item.get('valid') is True and type(item.get('handle')) is int,'Qualified full weapon identity required')
    h=item['handle'];require(h not in (0,0xfffffffe,0xffffffff) and 0<h<=0xffffffff and (h&0x7fff)==item.get('index'),'Invalid full handle')
    require('.?AVC_CSWeaponBase@@' in ancestry_names and item['rtti']['name'] in ancestry_names,'Current weapon-base ancestry required')
    p=int(item['entity'],0);require(0x10000<=p<0x7fffffffffff-0x1bc1,'Weapon read bounds')
    require(type(expected_context) is dict and 'weapon_context' in expected_context,'Fresh typed weapon context required')
    normalized_context=pause.copy(expected_context)
    pins=verify(); samples=[]

    def collect():
        before_context=context_reader()
        require(type(before_context) is dict and pause.copy(before_context)==normalized_context,'Fresh pre-read context differs from admitted context')
        before_identity=identity_at_index(h&0x7fff)
        require(before_identity==item,'Weapon identity changed before cache read')
        raw=b''
        try:
            raw=reader.read(p+0x1b80,0x41)
            if not isinstance(raw,bytes): raise ValueError('Cache read did not return bytes')
        except Exception as error:
            partial=getattr(error,'partial_bytes',None)
            if isinstance(partial,bytes): raw=partial
            sample=_state(raw,item,before_context,None)
            sample.update(status='read_unavailable',error={'type':type(error).__name__,'message':str(error)})
            samples.append(sample)
            error.holster_cache_raw_evidence={'sample':sample,'raw_hex':raw.hex(),'source_pins':pins,'acceptance':False}
            raise
        # Save the bytes before any post-read identity/context operation can
        # fail, so a failed qualification never loses the raw operand.
        sample=_state(raw,item,before_context,None)
        samples.append(sample)
        after_context=context_reader()
        sample['context_after']=after_context
        after_identity=identity_at_index(h&0x7fff)
        sample['identity_after']=after_identity
        require(pause.copy(after_context)==normalized_context,'Fresh post-read owner/parent/module context changed')
        require(after_identity==item,'Weapon identity changed after cache read')
        require(len(raw)==0x41,'Incomplete bounded 65-byte cache read')
        return sample

    try:
        observed=pause.collect_two_pass(reader,client_base,engine2_base,collect,context_reader,expected_context)
        require(len(samples)==2,'Cache collector did not execute exactly twice')
        a,b=observed['before'],observed['after']
        require(a['status']==b['status']=='observed','Incomplete cache sample')
        require(a['identity']==b['identity']==item and a['identity_after']==b['identity_after']==item,'Cache identity differs')
        require(a['raw_hex']==b['raw_hex'] and a['raw_length']==b['raw_length']==0x41,'Raw cache changed between exact two passes')
        require(a['context_before']==a['context_after']==b['context_before']==b['context_after']==normalized_context,
                'Fresh typed owner/scene-parent context changed across cache samples')
        observations=observed['observations']
        clocks=[c for row in observations for c in (row['client_before'],row['client_after'])]
        return {'status':'observed','identity':item,'before':a,'after':b,'raw_hex':a['raw_hex'],'raw_length':0x41,
            'raw_clock_bracket':clocks,'engine_pause_two_pass':observed,'source_pins':pins,
            'strict_client_cursor_equal':observed['strict_client_cursor_equal'],
            'strict_client_cursor_equal_scope':'diagnostic only; all external tick/time samples are diagnostic; engine pause and typed identity/cache equality remain hard',
            'sampled_state_equal':True,'diagnostic_only':True,'external_clock_phase_qualified':False,'exact_cache_sample_count':2,'native_calls_or_writes':False,
            'excluded_from_stable_admission':True,'GPU_visibility':'unproven'}
    except Exception as error:
        evidence={'samples':samples,'source_pins':pins,'acceptance':False,'measurement_unadmitted':True}
        nested=getattr(error,'engine_pause_two_pass_evidence',None)
        if nested is not None:evidence['engine_pause_two_pass']=nested
        try:error.holster_cache_raw_evidence=evidence
        except Exception:pass
        raise

def compare(a,b):
    aa=a.get('after',a);bb=b.get('after',b)
    strict_a=a.get('strict_client_cursor_equal');strict_b=b.get('strict_client_cursor_equal')
    return {'raw_equal':aa.get('identity')==bb.get('identity') and aa.get('raw_hex')==bb.get('raw_hex'),
        'strict_client_cursor_equal':(strict_a and strict_b) if type(strict_a) is bool and type(strict_b) is bool else None,
        'scope':'Exact raw cache/identity comparison; clock equality is separately diagnostic and appears in cache_two_pass'}

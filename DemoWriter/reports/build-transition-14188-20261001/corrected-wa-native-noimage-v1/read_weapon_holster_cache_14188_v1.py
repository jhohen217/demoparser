"""Pure current-hash holster cache observations; no calls, writes or matrix ABI guess."""
import hashlib,json,math,struct
from pathlib import Path
HERE=Path(__file__).resolve().parent
PROOF=HERE.parent/'current14188-awp-holster-static-root-v1.json'
PROOF_SHA='64AC9DF0331B881C3C0F0D3EBAE6DE0BFAA07DEF8C92C4643E9BB71E252C9CB0'
CLIENT_SHA='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def verify():
    require(sha(PROOF)==PROOF_SHA,'Current holster static proof changed');p=json.loads(PROOF.read_text());require(p['client_sha256']==CLIENT_SHA and p['program']=='client_9ddf30d68b8ef666.dll','Wrong static client/program');return {str(PROOF):PROOF_SHA,str(Path(__file__)):sha(__file__)}
def compare(a,b):
    return {'raw_equal':{k:a.get(k) for k in ('identity','status','raw_hex')}=={k:b.get(k) for k in ('identity','status','raw_hex')},
        'raw_clock_brackets_equal':a.get('raw_clock_bracket')==b.get('raw_clock_bracket'),
        'scope':'Byte/identity/status equality excludes render-frame observations; raw brackets retained'}
def snapshot(reader,item,identity_at_index,clock,*,admitted_client_sha256,ancestry_names):
    require(admitted_client_sha256==CLIENT_SHA,'Wrong admitted client')
    require(type(item) is dict and item.get('valid') is True and type(item.get('handle')) is int,'Qualified full weapon identity required')
    h=item['handle'];require(h not in (0,0xfffffffe,0xffffffff) and 0<h<=0xffffffff,'Invalid full handle')
    require('.?AVC_CSWeaponBase@@' in ancestry_names and item['rtti']['name'] in ancestry_names,'Current weapon-base ancestry required')
    p=int(item['entity'],0);require(0x10000<=p<0x7fffffffffff-0x1bc1,'Weapon read bounds')
    c0=clock();require(identity_at_index(h&0x7fff)==item,'Weapon identity changed before cache')
    out={'identity':item,'weapon_offset':'0x1b80','excluded_from_stable_admission':True,'native_calls_or_writes':False,'GPU_visibility':'unproven'}
    try:
        raw=reader.read(p+0x1b80,0x41);require(type(raw) is bytes and len(raw)==0x41,'Incomplete bounded cache read')
        floats=list(struct.unpack_from('<8f',raw,0x20))
        out.update(status='observed',raw_hex=raw.hex(),weapon_pointer_raw=hex(struct.unpack_from('<Q',raw,0)[0]),enabled_byte_raw=raw[8],
            cached_parent_full_handle_raw=struct.unpack_from('<I',raw,0xc)[0],weapon_bone_index_raw=struct.unpack_from('<i',raw,0x10)[0],
            attachment_index_raw=struct.unpack_from('<i',raw,0x14)[0],transform_32bytes_hex=raw[0x20:0x40].hex(),
            transform_float_words=floats if all(math.isfinite(f) for f in floats) else None,transform_float_words_finite=all(math.isfinite(f) for f in floats),attachment_byte_raw=raw[0x40],
            transform_format='32-byte native cache, not interpreted as row-major 3x4; no transform or attachment ordinal convention inferred')
    except (OSError,ValueError) as ex:out.update(status='read_unavailable',error={'type':type(ex).__name__,'message':str(ex)})
    require(identity_at_index(h&0x7fff)==item,'Weapon identity changed after cache');c1=clock()
    require({k:v for k,v in c0.items() if k!='client_frame'}=={k:v for k,v in c1.items() if k!='client_frame'},'Held cursor changed during cache observation')
    out['raw_clock_bracket']=[c0,c1];return out

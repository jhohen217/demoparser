"""Pure supplemental reads under the caller's current owned typed admission.

No process opening, calls, camera commands or writes. Object+48 is the raw byte
consumed by current3E6A70; its bit1 is the combined58/A8 setter output, not pixels.
Mutable bytes are recorded per pass, not smuggled into stable body admission.
"""
import hashlib,json,math,struct
from pathlib import Path
ROOT=Path('C:/demoparser/DemoWriter');HERE=Path(__file__).resolve().parent
CLIENT='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
PINS={HERE/'current14188-world-schema-v1.json':'4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C',ROOT/'reports/build-transition-14188-20261001/body-downstream-static-v1/findings.json':'8CC7F85C122E2B17482BCD82190E8C17F95D9AEDE85863B7F25AA182EA0C4C67',ROOT/'reports/build-transition-14188-20261001/body-downstream-static-v1/direct-pe-proof.json':'FD70A48185426BE174C4CD76D3DB82CB8FB3B2132C269351F3FD33C29ACFC5B4',ROOT/'reports/build-transition-14188-20261001/body-downstream-static-v1/ghidra-1.json':'6707DE15CC892C283BA557089B84AA86EE26BB07393E9DEE65C9840705F75ED5',ROOT/'reports/build-transition-14188-20261001/scene-rtti-ancestry-v1.json':'6737E0CD3E551A3B32836852AF92D49F0811629D80FDA93D0F9A061628CA4586'}
SCENES={(0x1c3eec8,0x1f0afd8),(0x1acae48,0x1eb8f60)}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def schema():
    for p,h in PINS.items():require(hashlib.sha256(p.read_bytes()).hexdigest().upper()==h,'Supplemental static proof changed: '+str(p))
    return json.loads((HERE/'current14188-world-schema-v1.json').read_text())['classes']
def snapshot(reader,identity,client_base,admitted_client_sha256,identity_at_index,clock_context,cap=8):
    require(admitted_client_sha256.upper()==CLIENT,'Wrong current client admission')
    require(type(cap) is int and 1<=cap<=8,'Object cap must be1..8')
    require(identity.get('valid') is True and identity.get('rtti',{}).get('name')=='.?AVC_CSPlayerPawn@@','Exact typed pawn required')
    h=identity.get('handle');i=identity.get('index')
    require(type(h) is int and h not in (0,0xfffffffe,0xffffffff) and 0<h<=0xffffffff and type(i) is int and h&0x7fff==i,'Invalid full pawn handle')
    s=schema();b=s['C_BaseEntity']['fields'];n=s['CGameSceneNode']['fields'];sk=s['CSkeletonInstance']['fields'];model=s['CModelState']['fields'];pawn=int(identity['entity'],0)
    def value(address,fmt):
        data=reader.read(address,struct.calcsize('<'+fmt));require(isinstance(data,bytes) and len(data)==struct.calcsize('<'+fmt),'Incomplete supplemental read');return struct.unpack('<'+fmt,data)[0]
    def pointer(address):
        p=value(address,'Q');require(0x10000<=p<0x7fffffffffff,'Invalid supplemental pointer');return p
    require(identity_at_index(i)==identity,'Initial full pawn identity differs')
    def sample():
        component=pointer(pawn+b['m_pRenderComponent']);vt=pointer(component);col=pointer(vt-8)
        require(vt==client_base+0x1acb2c8 and col==client_base+0x1eb92b8,'Current CRenderComponent primary VT/COL differs')
        owner=pointer(component+8);require(owner==pawn,'Render component owner differs')
        scene=pointer(pawn+b['m_pGameSceneNode']);svt=pointer(scene);scol=pointer(svt-8)
        require((svt-client_base,scol-client_base) in SCENES,'Current pawn skeleton primary VT/COL differs')
        require(pointer(scene+n['m_pOwner'])==pawn,'Pawn scene owner differs')
        count=value(component+0x38,'i');objects=value(component+0x40,'Q');require(0<=count<=65536,'Invalid object count')
        require(count==0 or 0x10000<=objects<0x7fffffffffff,'Nonempty list has invalid pointer')
        rows=[]
        for index in range(min(count,cap)):
            p=pointer(objects+index*8);flags=value(p+0x48,'B');rows.append({'pointer':p,'flags_plus48_u8':flags,'combined_visibility_bit1':bool(flags&2)})
        a=value(component+0x58,'B');z=value(component+0xa8,'B')
        transform=struct.unpack('<12f',reader.read(scene+n['m_nodeToWorld'],48));require(all(math.isfinite(x) for x in transform),'Nonfinite scene transform')
        return {'component':component,'vtable':vt,'locator':col,'owner':owner,'scene':scene,'scene_vtable':svt,'scene_locator':scol,'plus58_u8':a,'plusa8_u8':z,'combined_nonzero':bool(a and z),'object_count':count,'object_list':objects,'objects':rows,'list_truncated':count>cap,'scene_dormant_u8':value(scene+n['m_bDormant'],'B'),'mesh_group_mask':value(scene+sk['m_modelState']+model['m_MeshGroupMask'],'Q'),'scene_node_to_world_3x4':list(transform)}
    clocks=[clock_context()];before=sample();clocks.append(clock_context());after=sample();clocks.append(clock_context())
    require(identity_at_index(i)==identity,'Final full pawn identity differs')
    cursor=lambda c:{k:v for k,v in c.items() if k!='client_frame'}
    require(all(cursor(c)==cursor(clocks[0]) for c in clocks),'Held cursor changed during supplemental reads')
    keys=('component','vtable','locator','owner','scene','scene_vtable','scene_locator','object_count','object_list')
    structure_equal=all(before[k]==after[k] for k in keys) and [r['pointer'] for r in before['objects']]==[r['pointer'] for r in after['objects']]
    return {'schema':'owned-body-render-object-observation.14188.v1','identity':identity,'before':before,'after':after,'raw_clock_bracket':clocks,'structure_equal':structure_equal,'mutable_bytes_equal':before==after,'cap':cap,'caller_owned_process_image_full_identity_admission_required':True,'no_native_calls_or_writes':True,'GPU_visibility':'unproven','acceptance':False}

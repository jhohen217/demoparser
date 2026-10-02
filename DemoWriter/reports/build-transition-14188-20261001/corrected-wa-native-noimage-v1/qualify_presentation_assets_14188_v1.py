"""Bounded fresh shipped assets and current M4S RTTI/schema proof; no native."""
from pathlib import Path
import hashlib,json,re,struct,pefile
D=Path(__file__).resolve().parent;R=D.parents[2];A=R/'.scratch/current14188-presentation-assets-v1'
CLIENT=R/'reports/build-transition-14188-20261001/inputs/client_9ddf30d68b8ef666.dll';SHA='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def array(t,k):
    a=re.findall(r'\b'+re.escape(k)+r'\s*=\s*\[([^\]]*)\]',t,re.S);assert len(a)==1,k;return a[0]
extract=json.loads((A/'extraction.json').read_text(encoding='utf-8-sig'))
assert sha(extract['vpk']['path'])==extract['vpk']['sha256'] and sha(extract['cli']['path'])==extract['cli']['sha256']
models={}
for row in extract['outputs']:
    assert row['returncode']==0 and sha(row['stdout'])==row['stdout_sha256']
    text=Path(row['stdout']).read_text(encoding='utf-8-sig');name=re.findall(r'^\s*m_name\s*=\s*"([^"]+)"',text,re.M)[0]
    if row['key'] in ('phoenix','sas'):
        groups=re.findall(r'"([^"]+)"',array(text,'m_meshGroups'));third=sum(1<<i for i,v in enumerate(groups) if '#&thirdperson_' in v);first=sum(1<<i for i,v in enumerate(groups) if '#&firstperson_' in v)
        assert third and first and not third&first
        models[name]={'mesh_groups':groups,'thirdperson_group_bits':third,'firstperson_group_bits':first,'ref_mesh_group_masks':[int(x) for x in re.findall(r'\d+',array(text,'m_refMeshGroupMasks'))],'compiled_DATA':pin(row['stdout'])}
items=A/'item-schema/scripts/items/items_game.txt';it=items.read_text()
# Tokenize quoted strings (including embedded multiline KV text) as one token;
# indentation searches alone incorrectly find keys inside quoted template text.
tokens=[m for m in re.finditer(r'//[^\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+',it) if not m[0].startswith('//')]
pos=0
def text(t):return t[1:-1] if t.startswith('"') else t
def parse(stop=False):
    global pos
    rows=[]
    while pos<len(tokens):
        if tokens[pos][0]=='}':
            assert stop;end=tokens[pos].end();pos+=1;return rows,end
        key=tokens[pos];pos+=1;value=tokens[pos];pos+=1
        if value[0]=='{':
            body,end=parse(True);rows.append((text(key[0]),body,key.start(),end))
        else:rows.append((text(key[0]),text(value[0]),key.start(),value.end()))
    assert not stop;return rows,len(it)
roots,_=parse();games=[r for r in roots if r[0]=='items_game'];assert len(games)==1
def block(key,section='items'):
    parent=[r for r in games[0][1] if r[0]==section];assert parent,section
    # The shipped KV appends many items/prefabs sections. Require this exact
    # requested definition once across all sections, rather than choose a copy.
    rows=[r for group in parent for r in group[1] if r[0]==str(key)];assert len(rows)==1,key
    return it[rows[0][2]:rows[0][3]]
def quoted(b,k):
    v=re.findall(r'^\t\t\t"'+re.escape(k)+r'"\s+"([^"]+)"',b,re.M);assert len(v)==1,(k,v);return v[0]
knives={}
for i,key in [(516,'push'),(519,'ursus')]:
    b=block(i);model=quoted(b,'model_player');assert model==quoted(b,'model_world');assert ('m_name = "'+model+'"') in (A/(key+'-DATA.txt')).read_text()
    knives[str(i)]={'designer':quoted(b,'name'),'model_player':model,'model_world':model,'item_block_sha256':hashlib.sha256(b.encode()).hexdigest().upper(),'compiled_DATA':pin(A/(key+'-DATA.txt'))}
b=block(60);prefab=quoted(b,'prefab');p=block(prefab,'prefabs');model=quoted(p,'model_player');assert model==quoted(p,'model_world') and quoted(p,'item_class')=='weapon_m4a1';assert ('m_name = "'+model+'"') in (A/'m4s-DATA.txt').read_text()
assert sha(CLIENT)==SHA;raw=CLIENT.read_bytes();pe=pefile.PE(data=raw,fast_load=True);base=pe.OPTIONAL_HEADER.ImageBase
name=b'.?AVC_WeaponM4A1Silencer@@\0';positions=[m.start() for m in re.finditer(re.escape(name),raw)];assert len(positions)==1;td=pe.get_rva_from_offset(positions[0])-16
cols=[]
for sec in pe.sections:
    data=sec.get_data();rva=sec.VirtualAddress
    for match in re.finditer(re.escape(struct.pack('<I',td)),data):
        at=rva+match.start()-12
        if at<rva:continue
        vals=struct.unpack('<6I',pe.get_data(at,24))
        if vals[0]==1 and vals[1]==0 and vals[3]==td and vals[5]==at:cols.append((at,vals))
assert len(cols)==1,cols
col,values=cols[0];hier=values[4];_,attributes,count,array_rva=struct.unpack('<4I',pe.get_data(hier,16));assert 1<=count<=128
anc=[]
for at in struct.unpack('<'+'I'*count,pe.get_data(array_rva,4*count)):
    typ,contained,mdisp,pdisp,vdisp,attr=struct.unpack('<IIiiiI',pe.get_data(at,24));nm=pe.get_data(typ+16,256).split(b'\0')[0].decode();anc.append({'name':nm,'type_rva':hex(typ),'mdisp':mdisp,'pdisp':pdisp,'vdisp':vdisp,'attributes':attr})
assert '.?AVC_CSWeaponBase@@' in [r['name'] for r in anc]
vt=[]
for sec in pe.sections:
    for match in re.finditer(re.escape(struct.pack('<Q',base+col)),sec.get_data()):
        rva=sec.VirtualAddress+match.start()+8
        if rva%8==0:vt.append(rva)
assert len(vt)==1,vt
class_name=b'C_WeaponM4A1Silencer\0';names=[m.start() for m in re.finditer(re.escape(class_name),raw) if m.start()==0 or raw[m.start()-1]==0];assert len(names)==1
nrva=pe.get_rva_from_offset(names[0]);schema_rows=[]
for sec in pe.sections:
    for match in re.finditer(re.escape(struct.pack('<Q',base+nrva)),sec.get_data()):
        at=sec.VirtualAddress+match.start()-8
        if at>=sec.VirtualAddress and at%8==0:
            size,fields=struct.unpack('<IH',pe.get_data(at+0x20,6))
            if 0x1000<size<0x10000 and fields<1024:schema_rows.append({'class_record_rva':hex(at),'name':'C_WeaponM4A1Silencer','size':size,'field_count':fields,'raw_record_80':pe.get_data(at,80).hex()})
assert len(schema_rows)==1,schema_rows
result={'schema':'current14188-presentation-assets.v1','client':pin(CLIENT),'vpk':extract['vpk'],'vrf_cli':extract['cli'],'items_game':pin(items),'extraction_receipt':pin(A/'extraction.json'),'body_models':models,'knife_variants':knives,'m4s_exact_identity_branch':{'source_serialized_class':'CWeaponM4A1','source_subclass':4152478990,'source_item_def_index_may_be_absent':True,'native_rtti':'.?AVC_WeaponM4A1Silencer@@','native_item_definition_index':60,'designer':quoted(b,'name'),'prefab':prefab,'prefab_item_class':quoted(p,'item_class'),'model_player':model,'model_world':model,'compiled_DATA':pin(A/'m4s-DATA.txt'),'primary_vtable_rva':hex(vt[0]),'COL_rva':hex(col),'COL_bytes':pe.get_data(col,24).hex(),'schema':schema_rows[0],'RTTI_ancestry':anc},'no_native':True,'no_images':True,'GPU_visibility':'unproven','limits':['Mesh bits select named shipped groups; neither nonzero mask nor group selection proves final drawn pixels.','Exact source class/subclass branch does not alias other M4 classes or items.','Raw thirdperson mesh group selection is distinct from interpolation eligibility/object bit1.']}
out=D/'current14188-presentation-assets-v1.json'
with out.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'output':pin(out),'body_groups':{k:v['thirdperson_group_bits'] for k,v in models.items()},'m4s_primary_vtable':hex(vt[0]),'m4s_schema':schema_rows},indent=2))

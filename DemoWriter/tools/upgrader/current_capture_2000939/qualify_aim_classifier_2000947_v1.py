"""Qualify all weapon contexts by native CFG/token and shipped VData equivalence.

No native function is called. All branches, output stores and referenced
symbol names must agree with the previous fully modelled classifier. Its
weapon input data is independently re-read from the current installed VPK.
"""
import copy
import json
from pathlib import Path
import subprocess
import capstone
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
from ..weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from tools.weapon_zoo.catalog import _root_records,_direct_fields
from .locate_task_readers_2000946_v1 import candidates

PROFILE=Path(__file__).parents[1]/'profiles/aim_weapon_context_2000943_v2.json'
OUTPUT=PROFILE.with_name('aim_weapon_context_2000947_v1.json')


def create(path,value):
    with path.open('x',encoding='utf8',newline='')as stream:json.dump(value,stream,indent=2);stream.write('\n')
    return io.pin(path)


def main():
    proof_path=io.SCRATCH/'current-aim-classifier-equivalence-2000947-v1.json'
    io.require(not OUTPUT.exists()and not proof_path.exists(),'Fresh current classifier outputs required')
    previous_ref,previous=io.document(PROFILE.with_name('aim_weapon_context_2000946_v1.json'))
    pr,old=io.document(PROFILE);dr,discovery=io.document(old['discovery']['path']);vr,vdata=io.document(old['vdata']['path'])
    io.require(dr==old['discovery']and vr==old['vdata'],'Exact previous complete classifier/input facts required')
    io.require(previous['weapons'].keys()==old['weapons'].keys()and all(
        {k:v for k,v in previous['weapons'][name].items()if k!='trace'}==
        {k:v for k,v in row.items()if k!='trace'}for name,row in old['weapons'].items()),
        'Previous production classifier mapping differs from fully modeled source')
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll');vpk=io.pin(io.GAME/'csgo/pak01_dir.vpk')
    io.require(client['sha256']=='9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE','Reviewed current client required')
    image=static.Image(client['path'],client['sha256']);decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
    witnesses={};complete={}
    for w in old['witnesses']:
        raw=bytes.fromhex(w['bytes']);instructions=list(decoder.disasm(raw,int(w['rva'],16)))
        # The prior initializer capture ended within a mov displacement. Only
        # complete old instructions carry relocation evidence.
        raw=raw[:sum(i.size for i in instructions)];complete[w['name']]=raw
        matches=candidates(image,dict(w,bytes=raw.hex()));io.require(len(matches)==1,'Unique complete current witness required: '+w['name'])
        witnesses[w['name']]=dict(name=w['name'],**matches[0])
    classifier=witnesses['native_category_type_lookup'];start=int(classifier['rva'],16)
    old_start=int(old['witnesses'][0]['rva'],16);initializer=witnesses['weapon_category_and_name_initializers']
    init_start=int(initializer['rva'],16);init_end=init_start+len(bytes.fromhex(initializer['bytes']))
    names={};name=None;returned_name=None;intern_calls=set()
    for ins in image.linear(init_start,init_end):
        targets=static.rip_targets(image,ins)
        if ins.mnemonic=='lea'and ins.op_str.startswith('rcx, ')and len(targets)==1:
            value=image.cstr(targets[0]);io.require(value and value.startswith('weapon_'),'Named current weapon/category initializer required');name=value
        if ins.mnemonic=='call':
            io.require(name is not None and len(targets)==1,'Named symbol interning call required')
            returned_name=name;intern_calls.add(targets[0])
        if ins.mnemonic=='mov'and ins.op_str.endswith(', rax')and len(targets)==1:
            io.require(returned_name is not None,'Named symbol store required');names[targets[0]]=returned_name
    io.require(len(intern_calls)==1,'One symbol interning import required for the initializer witness')
    old_instructions=list(decoder.disasm(complete['native_category_type_lookup'],old_start))
    current=list(image.linear(start,start+len(complete['native_category_type_lookup'])))
    io.require(len(old_instructions)==len(current),'Complete classifier instruction count changed')
    old_globals=discovery['token_names'];branches=[];symbols=[]
    for before,after in zip(old_instructions,current):
        io.require(after.address-image.base-start==before.address-old_start and before.size==after.size,'Classifier instruction layout changed')
        if before.group(capstone.CS_GRP_JUMP):
            io.require(after.group(capstone.CS_GRP_JUMP)and before.operands[0].type==after.operands[0].type==capstone.x86.X86_OP_IMM,
                       'Direct classifier branch required')
            target=before.operands[0].imm-old_start
            io.require(after.operands[0].imm-image.base-start==target,'Classifier internal branch destination changed')
            branches.append(dict(offset=before.address-old_start,target_offset=target))
        old_rip=[before.address+before.size+o.mem.disp for o in before.operands if o.type==capstone.x86.X86_OP_MEM and o.mem.base==capstone.x86.X86_REG_RIP]
        targets=static.rip_targets(image,after)
        io.require(len(old_rip)==len(targets),'Classifier token load shape changed')
        for a,b in zip(old_rip,targets):
            io.require(hex(a)in old_globals and b in names and old_globals[hex(a)]['name']==names[b],
                       'Current classifier token identity differs: '+str((hex(a),hex(b),old_globals.get(hex(a)),names.get(b))))
            symbols.append(dict(offset=before.address-old_start,name=names[b],global_rva=hex(b)))
    ir,inheritance=io.document(io.SCRATCH/'current-aim-context-inheritance-2000943-v1.json')
    parts=[]
    for part in inheritance['parts']:
        matches=candidates(image,part);io.require(len(matches)==1,'Unique current cold/history witness required')
        parts.append(dict(name=part['name'],**matches[0]))
    history=parts[1];instructions=list(image.linear(int(history['rva'],16),int(history['rva'],16)+len(bytes.fromhex(history['bytes']))))
    call=instructions[-1];io.require(call.mnemonic=='call'and call.operands[0].imm-image.base==start,'Current history update calls the bound classifier')
    cold=int(parts[0]['rva'],16);fragment=image.fragment(cold);io.require(fragment is not None,'Cold-store function required')
    porter=static.Porter(image,image);types=[]
    for ins in image.linear(fragment[0],cold):
        for target in static.rip_targets(image,ins):
            kind=porter.rtti_kind(image,target)
            if kind==('vtable','.?AVCNmAimCSNode@@',0,0):types.append(dict(site=hex(ins.address-image.base),vtable=hex(target),type=kind))
    io.require(len(types)==1,'Cold constructor must bind the actual named Aim node')
    exporter_path=Path(vdata['exporter']['path'])
    exporter=io.opened(exporter_path,roots=(exporter_path.parent,))[0]
    io.require(exporter==vdata['exporter'],'Canonical VData exporter changed')
    entries,data_start=vpk_entries(Path(vpk['path']).read_bytes())
    _,resource=read_vpk_entry(Path(vpk['path']),data_start,entries['scripts/weapons.vdata_c'])
    done=subprocess.run([exporter['path'],'-i',vpk['path'],'-f','scripts/weapons.vdata_c','-b','DATA'],check=True,capture_output=True,timeout=60)
    io.require(0<len(done.stdout)<=2*1024**2,'Bounded current VData decode required');weapons={}
    for weapon,block in _root_records(done.stdout.decode('utf8')):
        if not weapon.startswith('weapon_'):continue
        fields=_direct_fields(block);io.require(weapon not in weapons,'Unique current VData root required')
        weapons[weapon]={k:fields[k]for k in ('m_eSilencerType','m_WeaponType','m_nPrimaryAmmoType','m_nSecondaryAmmoType')if k in fields}
    io.require(weapons==vdata['weapons'],'Weapon names/types/silencer/ammo inputs changed; derive new classifier paths')
    proof=dict(schema='current-aim-classifier-equivalence.2000947.v1',producer=io.pin(__file__),
        old_profile=pr,previous_production_profile=previous_ref,old_discovery=dr,old_vdata=vr,old_inheritance=ir,client=client,vpk=vpk,exporter=exporter,
        current_witnesses=list(witnesses.values()),classifier_instructions=len(current),branch_targets=branches,
        named_token_loads=symbols,initializer_named_globals={hex(k):v for k,v in names.items()},
        current_cold_history_witnesses=parts,named_cold_constructor=types,
        current_vdata_resource=resource,current_vdata=weapons,modeled_weapons=len(old['weapons']),
        native_calls=0,scope='Full classifier CFG/output-store equivalence and every referenced initialized symbol name; exact independently decoded current weapon VData inputs. This proves the same partial-update mapping, not action timing or pose accuracy.')
    ref=create(proof_path,proof)
    result=copy.deepcopy(old);result.update(schema='current-aim-weapon-context-profile.2000947.v1',client=client,vpk=vpk,
        discovery=ref,vdata=ref,witnesses=list(witnesses.values()),current_cold_history_witnesses=parts,static_equivalence=ref)
    result.pop('supersedes_rejected_zero_default_proposal',None)
    for row in result['weapons'].values():row['trace']=[hex(start+int(site,16)-old_start)for site in row['trace']]
    io.require(all(io.pin(f['path'])==f for f in (pr,dr,vr,ir,previous_ref,client,vpk))and
        io.opened(exporter_path,roots=(exporter_path.parent,))[0]==exporter,'Classifier inputs changed during qualification')
    print(json.dumps(dict(profile=create(OUTPUT,result),equivalence=ref,weapons=len(result['weapons']),native_calls=0)))


if __name__=='__main__':main()

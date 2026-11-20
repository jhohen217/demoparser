"""Create current reader profiles from independently relocated code/schema facts."""
import ast
import copy
import json
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
from ..weapon_model_resources_v1 import vpk_entries

HERE=Path(__file__).parent;PROFILES=HERE.parent/'profiles'


def create(path,value):
    raw=value if isinstance(value,str)else json.dumps(value,indent=2)+'\n'
    if path.exists():
        io.require(path.read_bytes()==raw.encode('utf8'),'Existing current output differs: '+str(path))
    else:
        with path.open('x',encoding='utf8',newline='')as stream:stream.write(raw)
    return io.pin(path)


def bind_resource_runtime(client, resource, rows, profile):
    porter = static.Porter(resource, resource)
    getters = {slot: int(rows[name]['matches'][0]['rva'], 16) for slot, name in (
        (33, 'binding_id_getter'), (34, 'binding_name_getter'), (36, 'binding_type_getter'))}
    system = []
    for ref in porter.old_abs_refs(getters[33]):
        table = ref-33*8
        if (porter.rtti_kind(resource, table) == ('vtable','.?AVCResourceSystem@@',0,0)
                and all(resource.u64(table+slot*8)-resource.base == rva for slot, rva in getters.items())):
            system.append(table)
    io.require(len(system) == 1, 'Unique named resource primary vtable and all three metadata slots required')
    profile['system_vtable_rva'] = system[0]
    thunk = int(rows['type_utils_thunk']['matches'][0]['rva'], 16)
    utils = [ref-7*8 for ref in porter.old_abs_refs(thunk)
             if porter.rtti_kind(resource, ref-7*8) == ('vtable','.?AVCResourceSystem@@',profile['utils_in_system'],0)]
    io.require(len(utils) == 1, 'Unique named resource-utils subobject vtable required')
    profile['utils_vtable_rva'] = utils[0]
    for field, name in [('system_global_rva','resource_system_query_callsite'),
                        ('utils_global_rva','resource_utils_type_callsite')]:
        instruction = client.decode(int(rows[name]['matches'][0]['rva'], 16))
        targets = static.rip_targets(client, instruction)
        io.require(instruction.mnemonic == 'mov' and len(targets) == 1, 'Unique current resource global load required')
        profile[field] = targets[0]
    io.require(getters == {33:0x13270,34:0x13350,36:0x13380}, 'Changed resource slot code requires reader implementation')
    profile['derived_metadata_slots'] = {str(slot): hex(rva) for slot, rva in getters.items()}


def main():
    evidence,p=io.document(io.SCRATCH/'task-reader-static-candidates-2000947-v1.json')
    io.require(not p['unresolved']and all(io.pin(r['path'])==r for r in p['current_modules']+p['old_profiles']),
               'Complete unchanged unique instruction relocations required')
    client,resource=p['current_modules'];c=static.Image(client['path'],client['sha256']);r=static.Image(resource['path'],resource['sha256'])
    rows={w['name']:w for values in p['groups'].values()for w in values}
    profiles={};outputs=[];sources=[]
    for family,old in zip(('context','cache','masks','resources'),p['old_profiles']):
        _,document=io.document(old['path']);current=copy.deepcopy(document)
        current['schema']=current['schema'].replace('2000943','2000947')
        if 'client'in current:current['client']=client
        if 'client_sha256'in current:current['client_sha256']=client['sha256']
        if 'module'in current:current['module']=resource
        current['relocation_evidence']=evidence
        for key in ('witnesses','client_witnesses'):
            if key in current:
                current[key]=[dict(name=w['name'],**rows[w['name']]['matches'][0])for w in document[key]]
        profiles[family]=current
    rp=profiles['resources']
    bind_resource_runtime(c, r, rows, rp)
    ref=create(PROFILES/'task_resource_bindings_2000947.json',rp);outputs.append(ref)
    profiles['masks']['resource_profile']=ref
    mapping={'context':('animtask_context_2000947_v2.json','readonly_animtask_context'),
             'cache':('task_pose_cache_2000947.json','readonly_task_pose_cache'),
             'masks':('task_mask_bindings_2000947.json','readonly_task_masks'),
             'resources':('task_resource_bindings_2000947.json','readonly_task_resources')}
    for family,(filename,helper)in mapping.items():
        profile_ref=ref if family=='resources'else create(PROFILES/filename,profiles[family])
        if family!='resources':outputs.append(profile_ref)
        source=HERE/(helper+'_2000943_v1.py');sources.append(io.pin(source));text=source.read_text(encoding='utf8')
        tree=ast.parse(text);old_sha=next(ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='PROFILE_SHA'for t in n.targets))
        io.require(text.count(old_sha)==1,'Exact helper profile literal required')
        outputs.append(create(HERE/(helper+'_2000947_v1.py'),text.replace('2000943','2000947').replace(old_sha,profile_ref['sha256'])))
    wire=HERE/'readonly_task_wire_state_2000943_v1.py';sources.append(io.pin(wire));text=wire.read_text(encoding='utf8')
    old='99A6720B29D8B477D55F0A2D7FD4333B5DF13F354BA723804E996BEAD1231AA8'
    io.require(text.count(old)==1,'One wire-state client guard required')
    outputs.append(create(HERE/'readonly_task_wire_state_2000947_v1.py',text.replace(old,client['sha256'])))
    identity_ref,identity=io.document(PROFILES/'weapon_identity_2000947.json')
    io.require(identity['client']==client,'Independently prepared current identity metadata required')
    outputs.extend([identity_ref,io.pin(HERE/'readonly_weapon_identity_2000947_v1.py')])
    vpk=io.pin(io.GAME/'csgo/pak01_dir.vpk');entries,_=vpk_entries(Path(vpk['path']).read_bytes())
    names=sorted(n for n in entries if n.startswith('animation/')and n.endswith(('.vnmgraph_c','.vnmclip_c')))
    io.require(0<len(names)<=4096,'Bounded current animation resource inventory required')
    inventory=create(io.SCRATCH/'current-installed-animation-names-2000947-v1.json',dict(schema='installed-animation-name-index.v1',vpk=vpk,names=names))
    io.require(all(io.pin(f['path'])==f for f in [*sources,*p['current_modules'],vpk]),'Preparation inputs changed')
    result=dict(schema='current-task-reader-family-static-preparation.2000947.v1',producer=io.pin(__file__),
        relocation_evidence=evidence,old_sources=sources,outputs=outputs,inventory=inventory,
        native_execution=False,live_resource_order_qualified=False,live_cache_qualified=False,
        method='PC-relative-only masks; exact members/immediates; containing code/direct predicate call for short witnesses; named primary/utils RTTI and all metadata slots; actual schema field records.')
    out=create(io.SCRATCH/'task-reader-family-preparation-2000947-v1.json',result)
    print(json.dumps(dict(report=out,outputs=len(outputs),animation_names=len(names),resource_globals={k:hex(rp[k])for k in ('system_global_rva','utils_global_rva')})))


if __name__=='__main__':main()

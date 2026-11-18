"""Relocate task-reader code witnesses in exact current PE files.

Only PC-relative branch/RIP displacements are masked. Object member offsets,
strides, type tags and all other immediate operands must match. Ambiguous
short fragments need an independently located containing code witness.
No native access or profile admission occurs here.
"""
import json
from pathlib import Path
import capstone
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
from .locate_pose_entity_globals_2000942_v1 import scan

PROFILES=Path(__file__).parents[1]/'profiles'


def masked_fragment(raw):
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
    mask=[]
    for instruction in decoder.disasm(raw,0):mask.extend(static.mask_of(instruction))
    # Existing witnesses sometimes end part way through their last instruction.
    # Retain that suffix verbatim rather than inventing an instruction layout.
    return mask+[False]*(len(raw)-len(mask))


def candidates(image,witness):
    raw=bytes.fromhex(witness['bytes']);mask=masked_fragment(raw)
    text=image.blob[image.text['raw']:image.text['raw']+image.text['rsize']]
    return [dict(rva=hex(image.text['va']+h),bytes=image.read(image.text['va']+h,len(raw)).hex())
            for h in scan(text,raw,mask)]


def main():
    out=io.SCRATCH/'task-reader-static-candidates-2000945-v3.json'
    io.require(not out.exists(),'Fresh task-reader discovery required')
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll');resource=io.pin(io.GAME/'bin/win64/resourcesystem.dll')
    io.require(client['sha256']=='47F5FE52F555B4E8A928740B9FB5CE6AB32BDA9E3A960494A5E39903311AE13C','Exact current client required')
    c=static.Image(client['path'],client['sha256']);r=static.Image(resource['path'],resource['sha256'])
    groups={};refs=[]
    for family,filename in [('context','animtask_context_2000943_v2.json'),
                            ('cache','task_pose_cache_2000943.json'),
                            ('masks','task_mask_bindings_2000943.json'),
                            ('resources','task_resource_bindings_2000943.json')]:
        ref,p=io.document(PROFILES/filename);refs.append(ref);rows=[]
        for key,image in [('witnesses',r if family=='resources'else c),('client_witnesses',c)]:
            for witness in p.get(key,[]):
                rows.append(dict(name=witness['name'],old_rva=witness['rva'],old_bytes=witness['bytes'],
                    module='resourcesystem.dll'if image is r else'client.dll',group=key,
                    matches=candidates(image,witness)))
        groups[family]=rows
    by_name={row['name']:row for rows in groups.values()for row in rows}
    # This short task-system load is physically inside the unique wrapper witness.
    graph=by_name['graph_task_system'];wrapper=by_name['graph_wrapper_passes_context']
    if len(wrapper['matches'])==1:
        lo=int(wrapper['matches'][0]['rva'],16);hi=lo+len(bytes.fromhex(wrapper['old_bytes']))
        graph['containing_witness']='graph_wrapper_passes_context'
        graph['matches']=[x for x in graph['matches']if lo<=int(x['rva'],16)<hi]
    base=by_name['controller_context_base'];predicate=by_name['context_validity_predicate']
    base['unfiltered_matches']=list(base['matches'])
    if len(predicate['matches'])==1:
        target=int(predicate['matches'][0]['rva'],16);matches=[]
        for candidate in base['matches']:
            at=int(candidate['rva'],16);instructions=list(c.linear(at,at+15))
            if (len(instructions)>=3 and instructions[1].mnemonic=='mov'and instructions[1].op_str=='rcx, r12'
                and instructions[2].mnemonic=='call'and instructions[2].operands[0].type==capstone.x86.X86_OP_IMM
                and instructions[2].operands[0].imm-c.base==target):
                matches.append(candidate)
        base['direct_call_witness']='context_validity_predicate';base['matches']=matches
    utils=by_name['resource_utils_type_callsite'];sample=by_name['sample_indexes_resource_table1f8']
    utils['unfiltered_matches']=list(utils['matches'])
    if len(sample['matches'])==1:
        containing=c.fragment(int(sample['matches'][0]['rva'],16))
        if containing:
            utils['containing_function_witness']='sample_indexes_resource_table1f8'
            utils['matches']=[x for x in utils['matches']if containing[0]<=int(x['rva'],16)<containing[1]]
    report=dict(schema='task-reader-static-candidates.2000945.v1',producer=io.pin(__file__),
        current_modules=[client,resource],old_profiles=refs,groups=groups,
        unresolved=[row['name']for rows in groups.values()for row in rows if len(row['matches'])!=1],
        native_execution=False,profiles_admitted=False,
        scope='Instruction pattern/data-member evidence only. Live pointer/container/resource semantics still require independent paired native checks.')
    report['supersedes']=io.pin(io.SCRATCH/'task-reader-static-candidates-2000945-v1.json')
    io.require(all(io.pin(f['path'])==f for f in [client,resource,*refs]),'Discovery inputs changed')
    with out.open('x',encoding='utf8')as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(out),matches={r['name']:len(r['matches'])for rows in groups.values()for r in rows},unresolved=report['unresolved'])))


if __name__=='__main__':main()

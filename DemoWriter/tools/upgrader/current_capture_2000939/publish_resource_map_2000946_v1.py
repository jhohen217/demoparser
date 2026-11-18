"""Publish exact current indices from complete independent native snapshots.

Every slot must agree across the observations and with the previous catalog.
The retained logical graph name is not a claimed live root-definition binding.
This does not qualify pose timing, resource portability, or conversion.
"""
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v1 import document
from ..task_resource_index_map_v1 import ResourceIndexMap

PROFILES=Path(__file__).parents[1]/'profiles'
CLIENT_SHA='39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D'
OBSERVATIONS=[
    ('2','pawn213-cutover-running-2000946-v1/result.json'),
    ('2','pawn213-cutover-aim-matched-running-2000946-v2/result.json'),
    ('65539','derived-balkan-running-reference-2000946-v1/result.json'),
]


def identity(value):
    return {k:value[k]for k in ('path','bytes','sha256')}


def snapshot(actor,key,prior,environment):
    context=actor['task_serialization_context'];resources=actor['task_resources'];masks=actor['task_mask_bindings']
    io.require(actor['two_pass_equal']and context['two_pass_equal']and resources['two_pass_equal']
        and resources['same_tick_time']and resources['complete_table']and not resources['unresolved_indices'],
        'Stable complete native resource table required')
    io.require(context['recipe_version']==int(key),'Exact observed recipe version required')
    io.require(identity(resources['module'])==environment['resource_system'],'Current native resource module required')
    entries=resources['entries'];count=resources['resource_count'];actual={}
    io.require(len(entries)==count,'Every native resource slot required')
    for entry in entries:
        index=entry['index']
        io.require(type(index)is int and index not in actual and not entry['is_null'],
                   'Unique non-null native resource slots required')
        actual[index]=(entry['compiled_name'],f"{entry['resource_id']:016X}")
    io.require(set(actual)==set(range(count)),'Complete contiguous native resource indices required')
    expected={row['indices'][key]:(row['name'],row['resource_id_hex'])
              for row in prior['resources']if key in row['indices']}
    io.require(actual==expected,'Current native resource identities or order differ; derive a new mapping')
    c=dict(resource_count=count,resource_index_bits=context['resource_index_bits'],
           mask_count=context['mask_vector_candidate']['count'],mask_index_bits=context['mask_index_bits'])
    io.require(context['resource_vector_candidate']['count']==count and c==prior['contexts'][key],
               'Current native context dimensions differ')
    io.require(masks['two_pass_equal']and masks['context_to_definition_index']==list(range(c['mask_count'])),
               'Stable complete native mask mapping required')
    return actual,c


def build(prior,observations,environment):
    ResourceIndexMap(prior)
    contexts={};tables={};union={};counts={}
    for key,record in observations:
        io.require(key in prior['contexts'],'Declared native context required')
        io.require(record['state']=='observations_collected'and record['process_exit_code']==0
            and not record['failures']and record['samples'],'Successful nonempty native observation required')
        for name in ('owned_process_closed','adapter_sources_unchanged','fps_limit_controls_restored',
                     'source_unchanged','runtime_unchanged','alias_removed','task_context_source_unchanged',
                     'task_resource_reader_unchanged','task_resource_names_source_unchanged','task_mask_reader_unchanged'):
            io.require(record.get(name)is True,'Native observation restoration/input check failed: '+name)
        io.require(not any(record[name]for name in ('frames_saved','process_memory_writes','engine_function_calls','dll_injection')),
                   'Read-only numeric native observations required')
        io.require(identity(record['modules']['client.dll'])==environment['client'],'Current native client required')
        for sample in record['samples']:
            io.require(not sample['errors']and not sample['scene_errors']and len(sample['actors'])==1,
                       'Unambiguous clean native sample required')
            actual,c=snapshot(sample['actors'][0],key,prior,environment)
            io.require(key not in tables or tables[key]==actual and contexts[key]==c,
                       'Native resource tables disagree across observations')
            tables[key]=actual;contexts[key]=c;counts[key]=counts.get(key,0)+1
    io.require(set(tables)=={'2','65539'},'Both complete resource contexts must be observed')
    for key,table in tables.items():
        for index,(name,resource_id)in table.items():
            row=union.setdefault(name,dict(name=name,resource_id_hex=resource_id,indices={}))
            io.require(row['resource_id_hex']==resource_id,'Cross-context resource identity disagreement')
            row['indices'][key]=index
    result=dict(schema='task-resource-index-map.2000946.v1',environment=environment,
        graph_resource_id_hex=prior['graph_resource_id_hex'],contexts=contexts,
        resources=sorted(union.values(),key=lambda row:row['name']),native_snapshot_counts=counts,
        graph_identity_scope='Retained logical graph resource-name identity from the previous qualified map. No current instance root-definition binding is claimed.',
        resource_order_portability_qualified=False,conversion_qualified=False)
    ResourceIndexMap(result)
    return result


def main():
    output=PROFILES/'task_resource_indices_2000946.json'
    io.require(not output.exists(),'Fresh current resource profile output required')
    prior_ref,prior=io.document(PROFILES/'task_resource_indices_2000945.json')
    environment=dict(client=io.pin(io.GAME/'csgo/bin/win64/client.dll'),
        resource_system=io.pin(io.GAME/'bin/win64/resourcesystem.dll'),vpk=io.pin(io.GAME/'csgo/pak01_dir.vpk'))
    io.require(environment['client']['sha256']==CLIENT_SHA,'Exact reviewed current client required')
    refs=[];observations=[];inputs=[]
    for key,path in OBSERVATIONS:
        ref,record=document(io.SCRATCH/path);refs.append(ref);observations.append((key,record))
        # The report certifies the owned source at shutdown. Recheck it now too.
        demo=identity(record['demo']);io.require(io.pin(demo['path'])==demo,'Observed demo changed')
        inputs.append(demo)
    result=build(prior,observations,environment)
    result.update(producer=io.pin(__file__),native_evidence=refs,prior_order_comparison=prior_ref)
    io.require(all(io.pin(ref['path'])==ref for ref in [prior_ref,*refs,*inputs,*environment.values()]),
               'Resource publication inputs changed')
    with output.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    admitted=ResourceIndexMap.current(output)
    io.require(admitted.document==result,'Published resource map differs')
    print(json.dumps(dict(profile=io.pin(output),resources=len(admitted.by_name),snapshots=result['native_snapshot_counts'])))


if __name__=='__main__':main()

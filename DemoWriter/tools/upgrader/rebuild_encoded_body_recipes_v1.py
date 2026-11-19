"""Rebuild all low2 recipes from an explicitly decoded converted body role.

This is an offline draft rebuild, not current-client playback qualification.
The unchanged baseline is regenerated and checked against the earlier causal
experiment. All living recipes in both outputs must completely round-trip.
"""
import argparse
import collections
import csv
import hashlib
import itertools
import json
from pathlib import Path
import struct
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .external_cs2_upgrader_v1 import EXE_SHA,normalize_opening,event_rows
from .task_resource_index_map_v2 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode,encode_fields


def recipe(row,context,mapping):
    topology=bytes.fromhex(row['topology_hex'])
    payload=bytes(int(row['b'+str(i)])for i in range(int(row['payload_len'])))
    decoded=decode(topology,payload,context)
    io.require(encode_fields(decoded['topology'])==topology and encode_fields(decoded['payload'])==payload,
        'Every complete topology and payload must round-trip')
    fields={r['name']:r['raw']for r in decoded['payload']['fields']}
    samples=[]
    for task in decoded['tasks']:
        if task['type_id']!=1:continue
        prefix=f"task{task['index']}.sample."
        index=fields[prefix+'resource_index']
        samples.append(dict(task=task['index'],resource_index=index,resource=mapping.resource_name(index,2),
            time_raw16=fields[prefix+'normalized_time_raw16']))
    return dict(topology_hex=topology.hex().upper(),payload_hex=payload.hex().upper(),samples=samples,
        blends=[r for r in decoded['payload']['fields']if'.blend.'in r['name']],
        aim=[r for r in decoded['payload']['fields']if'.aim.'in r['name']]),topology,payload


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('encoded-input','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);rr,role=document(a.encoded_input)
    io.require(role['schema']=='encoded-body-frame-input.v1'and role['all_selected_nonbody_fields_exact']
        and role['all_checkpoint_angles_exact']and not role['conversion_qualified'],
        'Complete readback-checked draft role required')
    original=role['original_source'];converted=role['converted_source']
    io.require(pin_demo(original['path'])==original and pin_demo(converted['path'])==converted,
        'Exact original and decoded converted DEMs required')
    cr,catalog=document(Path(role['original_catalog']['path']))
    io.require(cr==role['original_catalog'],'Original input catalog changed')
    source_events=event_rows(Path(original['path']));exe=io.ROOT/'cs2-demo-upgrade-0.2.1.exe'
    converter=io.pin(exe);io.require(converter['sha256']==EXE_SHA,'Exact external converter required')
    previous_ref,previous=document(io.SCRATCH/'external-motion-dependency-20261119-v1/comparison.json')
    io.require(previous['baseline_repeat_entire_file_identical'],'Previous unchanged repeat required')
    tools=Toolset();mapping=ResourceIndexMap.current();context=dict(mapping.context(2),recipe_version=2)
    a.out.mkdir();outputs={};runs={}
    for name,ref in [('baseline',original),('converted_body',converted)]:
        prepared,normalization=normalize_opening(Path(ref['path']).read_bytes())
        ip=a.out/(name+'-prepared.dem');ip.write_bytes(prepared);op=a.out/(name+'-low2.dem')
        done=subprocess.run([str(exe),'upgrade',str(ip),'-o',str(op),'--threads','4','--full-check','-v'],
            capture_output=True,cwd=a.out,timeout=1200)
        (a.out/(name+'-conversion.log')).write_bytes(done.stdout+done.stderr)
        io.require(done.returncode==0 and event_rows(op)==source_events,'Conversion or source-event preservation failed')
        outputs[name]=op;runs[name]=dict(prepared=pin_demo(ip),output=pin_demo(op),normalization=normalization)
    io.require(runs['baseline']['output']['sha256']==previous['conversions']['baseline']['output']['sha256'],
        'Unchanged entire-file baseline no longer reproduces')
    actors=[];total=0;temporaries=[]
    for entry in catalog['actors']:
        pawn=entry['actor']['pawn'];paths={}
        for name,demo in outputs.items():
            path=a.out/f'temporary-{pawn}-{name}.csv'
            subprocess.run([str(tools.tool('demo-writer')),'pose',str(demo),'--entity',str(pawn),
                '--from','1','--to','6570','--output',str(path)],check=True,capture_output=True,timeout=180)
            paths[name]=path;temporaries.append(io.pin(path))
        counts=collections.Counter();widths=collections.Counter();topologies=collections.Counter();digest=hashlib.sha256();focus=[]
        with paths['baseline'].open(newline='')as left,paths['converted_body'].open(newline='')as right:
            # The pose exporter emits entity-touched rows. Our explicit whole
            # schedule also touches inactive pawns which baseline packets skip.
            # Compare the complete living domain; retain both inactive counts.
            def living(stream,name):
                for row in csv.DictReader(stream):
                    if row['life_state']=='0':yield row
                    else:counts[name+'_inactive_export_rows']+=1
            for before,after in itertools.zip_longest(living(left,'baseline'),living(right,'converted')):
                io.require(before is not None and after is not None and before['tick']==after['tick']
                    and before['life_state']==after['life_state'],'Complete identical pawn row/life domain required')
                label=int(after['tick']);base,_,_=recipe(before,context,mapping);new,top,payload=recipe(after,context,mapping)
                counts['living_roundtrips']+=1;digest.update(struct.pack('<iI',label,len(payload))+top+payload)
                counts['payload_changed']+=base['payload_hex']!=new['payload_hex']
                counts['topology_changed']+=base['topology_hex']!=new['topology_hex']
                counts['sample_changed']+=base['samples']!=new['samples']
                counts['blend_changed']+=base['blends']!=new['blends']
                counts['aim_changed']+=base['aim']!=new['aim']
                widths[len(payload)]+=1;topologies[new['topology_hex']]+=1
                if pawn==152 and 427<=label<=461:focus.append(dict(label=label,baseline=base,converted=new))
        io.require(counts['living_roundtrips']==entry['alive_samples'],'All original living body updates required')
        total+=counts['living_roundtrips'];actors.append(dict(actor=entry['actor'],counts=dict(counts),
            payload_width_counts=dict(widths),topology_counts=dict(topologies),all_recipe_digest=digest.hexdigest().upper(),focus=focus))
        print(json.dumps(dict(pawn=pawn,**dict(counts))),flush=True)
    io.require(total==catalog['alive_actor_packet_cells']==41646,'Complete ten-pawn living history required')
    tools.check_unchanged();io.require(io.pin(a.encoded_input)==rr and pin_demo(original['path'])==original
        and pin_demo(converted['path'])==converted and io.pin(exe)==converter,'Rebuild input changed')
    doc=dict(schema='encoded-body-low2-rebuild.v1',producer=io.pin(__file__),encoded_input=rr,original_catalog=cr,
        converter=converter,toolset=tools.receipt(),resource_map=mapping.reference,context=context,
        previous_baseline_evidence=previous_ref,baseline_entire_file_reproduced=True,runs=runs,actors=actors,
        living_recipes_per_output=total,full_recipe_roundtrips=2*total,events_exact=len(source_events),
        temporary_exports=temporaries,all_living_recipes_roundtrip=True,
        current_version_timing_aim_resource_successors_applied=False,native_qualified=False,
        production_ready=False,conversion_qualified=False,
        scope='All living low2 recipes rebuilt continuously by the pinned EXE from the whole encoded draft. Current body branches and recoil translation remain draft; low2 protocol14155 output is not qualified for current client2000947.')
    path=a.out/'rebuild.json'
    with path.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(report=io.pin(path),living_recipes=total,roundtrips=2*total)))


if __name__=='__main__':main()

"""Join the corrected braking seam to native history and whole decoded recipes.

No source output is replaced, no recipe values are synthesized, and this FK
diagnostic neither calibrates a seam envelope nor proves a causal repair.
"""
import argparse
import collections
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo
from .animtask_context_codec_2000943_v1 import decode
from .compare_landing_causal_snapshots_v1 import snapshots,model_positions,differences,CHAIN
from .audit_remaining_task_inputs_v1 import endpoint_labels


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('comparison','task-inputs','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);cr,comparison=document(args.comparison);tr,tasks=document(args.task_inputs)
    pr,phase=document(tasks['phase']['path']);nr,native=document(tasks['native']['path']);er,epochs=document(tasks['epochs']['path'])
    io.require(pr==tasks['phase']==comparison['phase']and nr==tasks['native']==phase['observation']and er==phase['recipe_epochs']
        and native['demo']==tasks['candidate']and native['owned_process_closed']and native['process_exit_code']==0,
        'Exact unchanged closed C5 task/phase/native evidence required')
    io.require(pin_demo(tasks['candidate']['path'])==tasks['candidate']and tasks['all32resident_vectors_exact']
        and tasks['all32full_vectors_and_topologies_roundtrip'],'Complete current candidate identity required')
    target,=[r for r in comparison['rows']if r['previous_demo_label']==456 and r['demo_label']==457]
    io.require(target['classification']=='outside_observer_time_envelope','Actual corrected-clock braking failure required')
    first={};resident={};clock={}
    for row in phase['rows']:first.setdefault(row['label'],row)
    for window in native['running_windows']:
        for row in window['rows']:resident.setdefault(row['demo_label'],row)
    for row in epochs['rows']:
        io.require(row['resident_identity_binding_unambiguous'],'One exact task source binding required')
        for label,tick in zip(row['matched_packet_labels'],row['matched_packet_server_ticks'],strict=True):
            io.require(tick not in clock or clock[tick]==label,'One exact original packet clock required');clock[tick]=label
    recipes={}
    for row in tasks['rows']:
        label=row['label'];wire=resident[label]['graph_fields']['_observed_recipe_wire'];payload=bytes.fromhex(row['payload_hex'])
        io.require(wire['data_hex']==row['payload_hex']and wire['active_slot']==row['slot']and wire['version']==row['version'],
            'Exact resident bytes/slot/version required')
        decoded=decode(bytes.fromhex(row['topology_hex']),payload,row['context'])
        io.require(decoded['payload']==row['decoded_stream']and decoded['topology']==row['topology_stream'],
            'Every full vector and topology must round-trip again')
        recipes[label]=row
    io.require(sorted(recipes)==list(range(428,460)),'Every original32-label recipe required')
    sampled={label:endpoint_labels(first[label],clock)for label in range(454,460)}
    used_labels=sorted({label for result in sampled.values()for label in result['sampled_packet_labels']})
    label_ticks={label:tick for tick,label in clock.items()}
    required=[label_ticks[label]for label in used_labels];history=snapshots(native,required)
    rig=history['rig'];positions={tick:model_positions(history['poses'][tick],rig['names'],rig['parents'])for tick in required}
    steps=[]
    for before,after in zip(required,required[1:]):
        io.require(after==before+1,'Complete adjacent native history required')
        changed=differences(history['poses'][before],history['poses'][after],rig['names'])
        steps.append(dict(native_history_ticks=[before,after],packet_labels=[clock[before],clock[after]],
            chain_steps={name:math.dist(positions[before][name],positions[after][name])for name in CHAIN},changed_local_transforms=changed,
            root_relative_fk_is_double_precision_diagnostic=True))
    recipe_summary=[]
    for label in used_labels:
        recipe=recipes[label]
        recipe_summary.append(dict(label=label,source_server_tick=label_ticks[label],slot=recipe['slot'],version=recipe['version'],
            topology_hex=recipe['topology_hex'],samples=recipe['samples'],blend_fields=[f for f in recipe['decoded_stream']['fields']if '.blend.'in f['name']],
            aim_fields=[f for f in recipe['decoded_stream']['fields']if '.aim.'in f['name']],decoded_header=recipe['header']))
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase braking diagnostic required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(cr,tr,pr,nr,er):io.require(io.pin(ref['path'])==ref,'Braking diagnostic input changed')
    result=dict(schema='braking-sampled-task-and-native-history-diagnostic.v1',producer=io.pin(__file__),comparison=cr,task_inputs=tr,phase=pr,native=nr,epochs=er,
        candidate=tasks['candidate'],target_pair=[456,457],all32_recipes_rechecked=True,displayed_source_samples=sampled,
        recipes=recipe_summary,native_history_steps=steps,original_target_metrics=target['metrics'],original_target_observer_time=target['observer_time'],
        original_source_motion=target['source_sampled_motion'],all_named_local_changes_retained=True,
        native_pose_interpolation_reimplemented=False,graph_generation_time_qualified=False,root_cause_proved=False,
        candidate_changed=False,thresholds_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),sampled_packets=used_labels,native_chain_steps=[dict(pair=s['packet_labels'],ankle_R=s['chain_steps']['ankle_R'])for s in steps])))


if __name__=='__main__':main()

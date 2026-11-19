"""Build two one-publication causal diagnostics; never production repairs.

Hold either the complete Aim task scalars or the final unmasked base blend at
their preceding packet values. Preserve task topology, samplers, opaque bits,
all other fields, packet clocks and events. A changed pose is evidence of
influence, not authority to install the deliberately wrong held source input.
"""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v3 import document
from .animtask_context_codec_2000943_v1 import decode,encode_fields
from .audit_body_aim_candidate_v1 import audit
from .current_toolset_v1 import Toolset
from .audit_external_player_state_v1 import class_id


IDLE='animation/anims/world/rifle/rifle_ak/idle_ak.vnmclip_c'


def aim_fields(row):
    task,=[t for t in row['tasks']if t['type_id']==14];prefix=f"task{task['index']}.aim."
    return {f['name'][len(prefix):]:f for f in row['decoded_stream']['fields']if f['name'].startswith(prefix)}


def base_weight(row):
    idle={s['index']for s in row['samples']if s['clip']==IDLE}
    masked,=[t for t in row['tasks']if t['type_id']==8 and len(t['dependencies'])==2 and t['dependencies'][1]in idle]
    fields={f['name']:f for f in row['decoded_stream']['fields']};prefix=f"task{masked['index']}."
    io.require(fields[prefix+'blend.has_mask']['raw']==1 and fields[prefix+'mask.count']['raw']==1
        and fields[prefix+'mask.op0.kind']['raw']==0 and fields[prefix+'mask.op0.named_index']['raw']==0,
        'Exact observed masked AK idle layer required')
    base=row['tasks'][masked['dependencies'][0]];prefix=f"task{base['index']}."
    io.require(base['type_id']==7 and fields[prefix+'blend.has_mask']['raw']==0,'Unmasked final locomotion/landing base blend required')
    return fields[prefix+'blend.weight_raw8']


def hold(primary,previous,mode):
    io.require(primary['label']==435 and previous['label']==434 and primary['version']==previous['version']==65538,
               'Exact adjacent source publication and native version required')
    source=copy.deepcopy(primary['decoded_stream']);changes=[]
    if mode=='aim_hold':
        a,b=aim_fields(primary),aim_fields(previous)
        io.require(a.keys()==b.keys() and len(a)==14,'Every declared Aim field required')
        replacements={a[name]['name']:b[name]['raw']for name in a}
    else:
        io.require(mode=='landing_blend_hold','Explicit causal diagnostic mode required')
        a,b=base_weight(primary),base_weight(previous)
        io.require((a['raw'],b['raw'])==(239,159),'Exact measured base-blend progression required')
        replacements={a['name']:b['raw']}
    for field in source['fields']:
        if field['name']in replacements and field['raw']!=replacements[field['name']]:
            changes.append(dict(name=field['name'],offset=field['offset'],width=field['width'],before=field['raw'],after=replacements[field['name']]))
            field['raw']=replacements[field['name']]
    io.require(changes,'Causal diagnostic must change actual task input bits')
    blob=encode_fields(source);original=bytes.fromhex(primary['payload_hex']);top=bytes.fromhex(primary['topology_hex'])
    checked=decode(top,blob,primary['context'])
    io.require(checked['payload']==source and len(blob)==len(original),'Full task-vector round trip required')
    changed_bits={field['offset']+bit for field in changes for bit in range(field['width'])}
    io.require(all(not ((a^b)>>bit&1)or i*8+bit in changed_bits for i,(a,b)in enumerate(zip(original,blob,strict=True))for bit in range(8)),
               'No bit outside the declared task scalar intervals may change')
    return blob,changes


def save(path,value):
    with path.open('x',encoding='utf8',newline='')as f:json.dump(value,f,indent=2,allow_nan=False);f.write('\n')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('task-inputs','parent-plan','parent-capture','writer-proof','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);fresh_directory(args.out)
    tr,task=document(args.task_inputs);pr,plan=io.document(args.parent_plan);ar,attempt=io.document(args.parent_capture)
    io.require(task['schema']=='remaining-sampled-task-input-diagnostic.v1'and task['all32resident_vectors_exact'],
               'Complete32-vector exact resident/source comparison required')
    io.require(task['candidate']==plan['source'] and attempt['observation']==task['native'] and attempt['capture_python_exit_code']==0,
               'Same qualified C5 parent capture and plan required')
    source=Path(plan['source']['path']);io.require(pin_demo(source)==plan['source'],'Original C5 changed')
    wr,writer_proof=io.document(args.writer_proof);writer=io.pin(writer_proof['writer']['path'])
    io.require(writer_proof['schema']=='source-proven-earlier-body-interval.v1'and writer==writer_proof['writer']
        and writer['sha256']=='F6240F78A18E74FB95AE603A6503E9204EFE7DAFA9E0EDD1F59B7C466D4A8D2F',
        'Pinned indexed replacement writer from the qualified body-builder ancestry required')
    rows={r['label']:r for r in task['rows']};primary,previous=rows[435],rows[434]
    tools=Toolset();cid=class_id(source.read_bytes(),'CCSPlayerPawn');pawn=task['pawn'];serial=task['pawn_wire_handle']>>14
    io.require(pawn==152 and task['pawn_wire_handle']==1654936,'Exact original pawn generation required')
    args.out.mkdir();entries=[]
    original_command=attempt['command']
    def entry(name,candidate,proof=None):
        revised=copy.deepcopy(plan);revised.update(source=candidate,purpose='Controlled one-publication causal diagnostic; no calibration, accuracy, promotion or conversion claim.',
            causal_case=name,parent_plan=pr,source_revision=proof or plan['source_revision'])
        pp=args.out/(name+'.plan.json');save(pp,revised)
        output=args.out/(name+'-native');command=list(original_command)
        command[command.index('--demo')+1]=candidate['path'];command[command.index('--sha256')+1]=candidate['sha256']
        command[command.index('--out')+1]=str(output)
        return dict(name=name,candidate=candidate,build=proof,plan=io.pin(pp),out=str(output),command=command)
    entries.append(entry('baseline',plan['source']))
    for mode in ('aim_hold','landing_blend_hold'):
        folder=args.out/mode;folder.mkdir();payload,changes=hold(primary,previous,mode)
        original=bytes.fromhex(primary['payload_hex']);writes=[dict(tick=435,entity_index=pawn,class_id=cid,serial=serial,
            field_path=[9,33,i],value=dict(type='u32',value=value))for i,value in enumerate(payload)if value!=original[i]]
        schedule=folder/'schedule.json';save(schedule,dict(writes=writes));candidate=folder/'candidate.dem'
        command=[writer['path'],'--replace-existing-delta-writes','--allow-create-writes',str(source),str(schedule),str(candidate)]
        process=subprocess.run(command,capture_output=True,text=True,timeout=180);(folder/'scheduler.log').write_text(process.stdout+process.stderr,encoding='utf8');process.check_returncode()
        checks=audit(tools,source,candidate,[dict(tick=435,pawn=pawn,serial=serial,slot=primary['slot'],
            topology=bytes.fromhex(primary['topology_hex']),payload=payload)],class_id=cid,target_version=65538,scopes=[(pawn,435,435)],last_tick=6570,out=folder)
        result=dict(schema='one-publication-causal-task-probe.v1',producer=io.pin(__file__),task_inputs=tr,parent=plan['source'],candidate=pin_demo(candidate),
            mode=mode,tick=435,pawn=pawn,serial=serial,slot=primary['slot'],changes=changes,schedule=io.pin(schedule),writer=writer,writer_proof=wr,tools=tools.receipt(),checks=checks,
            deliberate_counterfactual=True,production_repair=False,calibration_admission=False,conversion_qualified=False,promoted=False)
        report=folder/'result.json';save(report,result);entries.append(entry(mode,result['candidate'],io.pin(report)))
    tools.check_unchanged();io.require(all(io.pin(r['path'])==r for r in(tr,pr,ar,wr,writer))and pin_demo(source)==plan['source'],'Causal input changed')
    policy=dict(schema='landing-task-causal-comparison-policy.v1',producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),
        task_inputs=tr,parent_plan=pr,parent_capture=ar,entries=entries,writer=writer,writer_proof=wr,tools=tools.receipt(),selected_window=[428,459],
        changed_publication=435,prior_publication=434,observed_seam=[435,436],sampled_body_pair=[434,435],
        required_snapshot_ticks=list(range(137100,137106)),require_unique_mode0_pose_per_tick=True,
        baseline_control='Fresh unchanged C5 primary local transforms on root/pelvis/legs must be bit-exact to the retained C5 source-clock snapshots; otherwise causal inference refuses.',
        probes='Compare all named local transforms at every required tick; Aim probe must change some upper-body transform to establish input consumption. Ankle chain/root/pelvis bit equality is measured, never assumed.',
        baseline_criterion='Exact component bits, no learned tolerance or clock fit. Preserve every snapshot variant/refusal. Causal absence is scoped to these supplied fields and observations.',
        sample_clock='Actual retained primary history tick, exact model/generation and source publication; never a chosen display-label offset or graph generation timestamp.',
        every_case_and_all32_labels_required=True,existing130references_preserved=True,thresholds_changed=False,
        production_candidate_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    save(args.out/'policy.json',policy)
    print(json.dumps(dict(policy=io.pin(args.out/'policy.json'),entries=[dict(name=e['name'],candidate=e['candidate'],plan=e['plan'])for e in entries])))


if __name__=='__main__':main()

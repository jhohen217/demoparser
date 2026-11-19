"""Bind a cold-replayed registration-only successor to the complete pose gate.

All130 references, both207-pair controls, the original19 candidate pairs and
the historical failed entry evidence remain unchanged and independently pinned.
"""
import argparse
import copy
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo,read_demo
from .ground_context_seam_policy_v4 import design_at
from .bind_recoil_revision_validation_v1 import validate_transition
from replace_resource_manifest_paths import repair


def registration_chain(parent,weapon_path,window_path):
    refs=[];current=parent
    for path,schema,command in ((weapon_path,'current-weapon-precache-path-repair.v1',8),
                                (window_path,'current-window-precache-path-repair.v1',15)):
        ref,build=io.document(path)
        io.require(build['schema']==schema and build['parent']==current
                   and build['entity_and_recipe_packet_frames_byte_exact'] and build['events_preserved']==768
                   and build['all_other_manifest_ordinals_and_paths_preserved']
                   and not build['conversion_qualified'] and not build['promoted'],'Exact registration-only chain required')
        for producer in ('producer','rewriter'):
            io.require(io.pin(build[producer]['path'])==build[producer],'Registration producer changed')
        io.require(pin_demo(current['path'])==current and pin_demo(build['candidate']['path'])==build['candidate'],
                   'Exact registration input/output required')
        selected=build['selected_manifest_occurrences']
        io.require(len(selected)==1 and selected[0]['command']==command,'One declared registration manifest per stage required')
        mapping={old.removesuffix('_c'):new.removesuffix('_c') for old,new in build['mapping'].items()}
        encoded,receipt=repair(read_demo(current['path']),mapping,current['sha256'],selected[0]['manifest_sha256'])
        io.require(encoded==read_demo(build['candidate']['path']) and receipt==build['manifest_repair'],
                   'Complete cold replay of all registered paths, ordinals and complementary wire bytes required')
        refs.append(ref);current=build['candidate']
    return refs,current


def validate_binding(design):
    dr,parent=design_at(design['previous_design']['path'])
    io.require(dr==design['previous_design'],'Parent design changed')
    validate_transition(parent,design)
    binding=design['source_revision_binding']
    io.require(binding['kind']=='registration_only' and binding['prior_source_revision_binding']==parent['source_revision_binding']
               and binding['candidate_bytes_changed'] and not binding['prior_failed_results_replaced']
               and binding['entry_remains_unqualified'],'Complete unchanged failed-entry ancestry required')
    chain,candidate=registration_chain(parent['candidate'],*[r['path'] for r in binding['registration_chain']])
    io.require(chain==binding['registration_chain'] and candidate==design['candidate'],'Exact candidate chain required')
    pr,prior=document(binding['prior_comparison']['path'])
    io.require(pr==binding['prior_comparison'] and prior['design']==dr and prior['mode']=='candidate'
               and prior['focus_gate']['expected_pairs']==19 and prior['focus_gate']['passed'],
               'Actual complete parent candidate result must be preserved')
    for ref,key in ((binding['native_resource_audit'],'all_window_registration_checks_passed'),
                    (binding['native_binding_audit'],'diagnostic_gate_pass')):
        nr,native=document(ref['path'])
        io.require(nr==ref and native[key] and io.pin(native['producer']['path'])==native['producer'],
                   'Exact successful native registration/model binding evidence required')
        policy_ref,policy=io.document(native['policy']['path'])
        io.require(policy_ref==native['policy'] and policy['candidate']==candidate,'Native gate binds another candidate')
    return parent,binding


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','weapon-construction','window-construction','native-resource-audit','native-binding-audit','prior-comparison','out-prefix'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    dr,parent=design_at(args.design)
    chain,candidate=registration_chain(parent['candidate'],args.weapon_construction,args.window_construction)
    nr,native=document(args.native_resource_audit);mr,models=document(args.native_binding_audit)
    pr,prior=document(args.prior_comparison)
    prefix=args.out_prefix
    io.require(prefix.is_absolute() and prefix.is_relative_to(io.SCRATCH),'Dockcase validation prefix required')
    io.ordinary_path(prefix.parent,(io.SCRATCH,))
    def write(path,value):
        io.require(not path.exists(),'Fresh immutable validation artifact required')
        with path.open('x',encoding='utf8',newline='')as stream:json.dump(value,stream,indent=2,allow_nan=False);stream.write('\n')
        return io.pin(path)
    successor=copy.deepcopy(parent);plans={}
    for name,ref in parent['capture_plans'].items():
        original,plan=io.document(ref['path']);io.require(original==ref,'Capture plan changed')
        if name=='candidate':
            io.require(plan['source']==parent['candidate'],'Parent candidate plan differs')
            plan=dict(plan,source=candidate,previous=ref,source_revision=chain[-1],
                purpose='C5 registration-only successor; unchanged130reference ancestry, both207controls and19focus pairs; entry remains unqualified.')
        plans[name]=write(Path(str(prefix)+'.'+name+'-plan.json'),plan)
    successor.update(producer=io.pin(__file__),sealed_at_unix_ns=time.time_ns(),candidate=candidate,capture_plans=plans,
        previous_design=dr,source_revision_binding=dict(kind='registration_only',registration_chain=chain,
            construction=chain[-1],native_resource_audit=nr,native_binding_audit=mr,prior_comparison=pr,
            prior_source_revision_binding=parent['source_revision_binding'],candidate_bytes_changed=True,
            prior_failed_results_replaced=False,entry_remains_unqualified=True))
    for name,row in successor['controls'].items():
        target=Path(str(prefix)+'-'+name)/'result.json';io.require(not target.parent.exists(),'Control destination must predate no capture')
        row['observation']=str(target)
    target=Path(str(prefix)+'-candidate')/'result.json';io.require(not target.parent.exists(),'Fresh candidate destination required')
    successor['candidate_capture']['candidate_observation']=str(target)
    validate_binding(successor)
    out=Path(str(prefix)+'.design.json');ref=write(out,successor);design_at(out)
    io.require(io.pin(args.design)==dr and io.pin(args.prior_comparison)==pr and
               io.pin(args.native_resource_audit)==nr and io.pin(args.native_binding_audit)==mr,'Binding parents changed')
    print(json.dumps(dict(design=ref,candidate=candidate,references=130,controls_each=207,candidate_pairs=19,
                         all_entity_animation_packets_byte_exact=True,conversion_qualified=False)))


if __name__=='__main__':main()

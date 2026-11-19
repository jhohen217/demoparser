"""Verify every declared obsolete weapon load failure disappears in both runs."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo,read_demo
from .external_cs2_upgrader_v1 import wire
from .numeric_report_io_v3 import document
from tools.source2_resource_id import resource_id


def failed_paths(text):
    return sorted(set(re.findall(r'Failed loading resource "([^"]+)"',text)))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','playback-audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase audit required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    pr,policy=io.document(args.policy)
    br,build=io.document(policy['construction']['path'])
    rr,playback=io.document(args.playback_audit)
    io.require(br==policy['construction'] and build['candidate']==policy['candidate']
               and build['parent']==policy['parent_candidate'] and playback['policy']==pr
               and playback['diagnostic_gate_pass'] and build['entity_and_recipe_packet_frames_byte_exact'],
               'Exact current construction and successful complete playback gates required')
    io.require(io.pin(build['producer']['path'])==build['producer']
               and pin_demo(build['candidate']['path'])==build['candidate']
               and pin_demo(build['parent']['path'])==build['parent'], 'Construction source/input changed')
    before,after=list(wire.frames(read_demo(build['parent']['path']))),list(wire.frames(read_demo(build['candidate']['path'])))
    io.require(len(before)==len(after) and all(a[1:3]==b[1:3] for a,b in zip(before,after,strict=True)),
               'Every frame command/tick must remain exact')
    changed=[i for i,(a,b)in enumerate(zip(before,after,strict=True))if a[4]!=b[4]]
    io.require(changed==build['changed_frames'] and all(before[i][1]&~64==8 for i in changed),
               'Entity,recipe,checkpoint and other frames must remain byte-exact')
    old_log_ref=io.pin(policy['parent_native_log']['path'])
    io.require(old_log_ref==policy['parent_native_log'],'Comparison log changed')
    original=failed_paths(Path(old_log_ref['path']).read_text(encoding='utf8'))
    required=set(policy['expected_removed_warning_paths'])
    io.require(required==set(build['mapping']) and required<=set(original),
               'Every declared weapon path must be an actual parent load failure')
    runs=[]
    for declared,observed in zip(policy['entries'],playback['entries'],strict=True):
        nr,native=document(Path(declared['output'])/'result.json')
        io.require(nr==observed['native'] and observed['passed'],'Actual passed native observation required')
        path=Path(declared['output'])/'netcon.private.log';log_ref=io.pin(path)
        current=failed_paths(path.read_text(encoding='utf8'))
        remaining_required=sorted(required & set(current));introduced=sorted(set(current)-set(original))
        runs.append(dict(role=declared['role'],native=nr,log=log_ref,failed_loading_paths=current,
            original_failed_paths=len(original),current_failed_paths=len(current),
            removed_paths=sorted(set(original)-set(current)),remaining_declared_weapon_failures=remaining_required,
            introduced_failed_paths=introduced,weapon_registration_gate_pass=not remaining_required and not introduced))
    tools=Toolset()
    ids=args.out.with_name(args.out.stem+'.typed-ids.json')
    typed=args.out.with_name(args.out.stem+'.typed-models.json')
    io.require(not ids.exists() and not typed.exists(),'Fresh typed audit outputs required')
    with ids.open('x',encoding='utf8',newline='')as stream:
        json.dump(dict(candidate_path_resource_ids={p:f'0x{resource_id(p.removesuffix("_c")):016X}'for p in sorted(required)}),stream,indent=2)
        stream.write('\n')
    command=[str(tools.tool('audit-typed-resource-handles')),build['candidate']['path'],str(ids),str(typed)]
    process=subprocess.run(command,capture_output=True,text=True,timeout=180)
    io.require(process.returncode==0,'Whole-demo typed resource audit failed')
    typed_ref,values=io.document(typed)
    io.require(values['source_demo_sha256']==build['candidate']['sha256'] and not values['matches'],
               'Obsolete live resource handles remain')
    tools.check_unchanged()
    result=dict(schema='current-weapon-precache-native-audit.v1',producer=io.pin(__file__),policy=pr,
        construction=br,playback_audit=rr,parent_log=old_log_ref,required_removed_paths=sorted(required),runs=runs,
        typed_resource_audit=typed_ref,typed_candidate_ids=io.pin(ids),toolset=tools.receipt(),
        typed_command=command,typed_exit_code=process.returncode,typed_stdout=process.stdout[-4000:],
        all_weapon_registration_checks_passed=all(r['weapon_registration_gate_pass']for r in runs),
        all_resource_loading_clean=all(not r['failed_loading_paths']for r in runs),
        native_pose_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False)
    io.require(io.pin(args.policy)==pr and io.pin(args.playback_audit)==rr,'Audit parents changed')
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),weapon_registration_gate=result['all_weapon_registration_checks_passed'],
        counts=[r['current_failed_paths']for r in runs],all_loading_clean=result['all_resource_loading_clean'])))


if __name__=='__main__':
    main()

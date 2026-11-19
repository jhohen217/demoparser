"""Verify observed native model IDs/names against current CRC-checked assets.

Availability is distinct from draw submission, visibility, materials and light
probes. No model data is copied and no runtime is launched or changed.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import numeric_evidence_destination_2000947_v1 as large
from .numeric_report_io_v3 import document
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from tools.source2_resource_id import resource_id


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--census-audit',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    ar,audit=io.document(args.census_audit)
    io.require(audit['diagnostic_gate_pass'] and not audit['control_only']
               and [e['role']for e in audit['entries']]==['genuine-control','candidate'],
               'Successful complete positive-control and candidate census required')
    io.require(io.pin(audit['producer']['path'])==audit['producer'],'Census audit producer changed')
    observed={};native_refs=[]
    for entry in audit['entries']:
        nr,native=document(entry['native']['path'])
        io.require(nr==entry['native'] and entry['passed'],'Exact successful native observation required')
        native_refs.append(nr)
        for sample in native['samples']:
            census=sample['owned_model_inventory']['all_scene_binding_census']
            for binding in census['bindings'].values():
                io.require(binding['named_identity_qualified'] and binding['type_is_model'],'Named actual model binding required')
                name=binding['resolved_resource_name'].removesuffix('_c')
                value=int(binding['resource_id'],16)
                io.require(value==resource_id(name),'Live binding resource ID differs from its exact name')
                item=observed.setdefault(name,dict(resource_id=binding['resource_id'],roles=set(),labels=set()))
                io.require(item['resource_id']==binding['resource_id'],'One name has multiple resource IDs')
                item['roles'].add(entry['role']);item['labels'].add((entry['role'],sample['actual_paused_console_label']))
    archives=[]
    for path in (io.GAME/'csgo/pak01_dir.vpk',io.GAME/'csgo/maps/de_nuke.vpk',io.GAME/'core/pak01_dir.vpk'):
        ref=large.pin(path);entries,start=vpk_entries(path.read_bytes())
        archives.append((ref,entries,start))
    assets=[]
    for name,observation in sorted(observed.items()):
        compiled=name+'_c';matches=[]
        for archive,entries,start in archives:
            if compiled not in entries:continue
            raw,proof=read_vpk_entry(archive['path'],start,entries[compiled])
            matches.append(dict(directory_archive=archive,path=compiled,compiled_bytes=len(raw),**proof))
        io.require(matches,'Observed model has no installed compiled payload: '+compiled)
        io.require(len({row['sha256']for row in matches})==1,
                   'Different mounted archives contain ambiguous model payloads: '+compiled)
        assets.append(dict(name=name,resource_id=observation['resource_id'],roles=sorted(observation['roles']),
                           observed_labels=[dict(role=role,tick=tick)for role,tick in sorted(observation['labels'])],
                           compiled_payloads=matches))
    for ref,_,_ in archives:io.require(large.pin(ref['path'])==ref,'Installed archive directory changed')
    for ref in native_refs:io.require(large.pin(ref['path'])==ref,'Native census evidence changed')
    io.require(io.pin(args.census_audit)==ar,'Census audit changed')
    report=dict(schema='native-bound-model-asset-availability.2000947.v1',producer=io.pin(__file__),census_audit=ar,
        native_observations=native_refs,archive_directories=[ref for ref,_,_ in archives],models=assets,
        unique_models=len(assets),all_observed_resource_ids_match_names=True,
        all_observed_models_have_crc_checked_compiled_payloads=True,conflicting_archive_payloads=0,
        renderer_submission_qualified=False,visibility_qualified=False,materials_or_light_probes_qualified=False,
        all_demo_ticks_qualified=False,native_pose_accuracy_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),models=len(assets),all_compiled_assets_available=True)))


if __name__=='__main__':main()

"""Build a registration-only window candidate from explicit content comparison.

This is an unpromoted test candidate. July 2025 historical-name assets do not
establish original December 2024 map fidelity or a rendered ERROR-free result.
"""
import argparse
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import numeric_evidence_destination_2000947_v1 as large
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire, payload, event_rows
from .window_resource_comparison_v1 import WINDOW
from replace_resource_manifest_paths import repair, manifest_inventory


def registration_plan(records, comparison):
    io.require(comparison['schema'] == 'nuke-window-resource-content-comparison.v1'
               and comparison['all_decoded_geometry_attributes_indices_transforms_equal']
               and comparison['all_shared_model_mesh_reference_data_equal'], 'Complete content comparison required')
    mapping = comparison['mapping']
    io.require(len(mapping) == len(set(mapping.values())) == 8
               and all(WINDOW.fullmatch(old) and WINDOW.fullmatch(new) and old != new for old,new in mapping.items()),
               'Eight distinct complete window aliases required')
    by_role = {role:{r['path'] for r in comparison['models'] if r['role'] == role} for role in ('historical','current')}
    io.require(by_role['historical'] == set(mapping) and by_role['current'] == set(mapping.values())
               and len({r['geometry_sha256'] for r in comparison['models']}) == 1
               and len({r['profile_sha256'] for r in comparison['models']}) == 1,
               'Every selected alias must belong to the same compared content group')
    replacements = {old.removesuffix('_c'):new.removesuffix('_c') for old,new in mapping.items()}
    selected = [r for r in records if set(r['paths']) & replacements.keys()]
    io.require(len(selected) == 1 and selected[0]['command'] == 15 and selected[0]['network_type'] == 8
               and set(selected[0]['paths']) & replacements.keys() == replacements.keys(),
               'One complete header-referenced SpawnGroups window manifest required')
    return replacements,selected


def verify_changed_frame(before, after):
    io.require(before[1]&~64 == after[1]&~64 == 15, 'Only DEM_SpawnGroups may change')
    fields_before,fields_after = list(wire.fields(payload(before))),list(wire.fields(payload(after)))
    io.require(len(fields_before) == len(fields_after), 'SpawnGroups field count changed')
    changed_messages = 0
    for old,new in zip(fields_before,fields_after,strict=True):
        io.require(old[:2] == new[:2], 'SpawnGroups field identity/order changed')
        if old[3] == new[3]: continue
        io.require(old[:2] == (3,2), 'Non-network SpawnGroups field changed')
        messages_before,messages_after = list(wire.messages(old[2])),list(wire.messages(new[2]))
        io.require(len(messages_before) == len(messages_after), 'SpawnGroups network message count changed')
        for a,b in zip(messages_before,messages_after,strict=True):
            io.require(a[0] == b[0], 'Network message order/type changed')
            if a[2] == b[2]: continue
            io.require(a[0] == 8 and [r for n,w,v,r in wire.fields(a[1]) if n != 8] ==
                       [r for n,w,v,r in wire.fields(b[1]) if n != 8], 'Only manifest field8 of network8 may change')
            changed_messages += 1
    io.require(changed_messages == 1, 'Exactly one manifest-bearing network message may change')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('demo','comparison','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    parent = pin_demo(args.demo)
    cr,comparison = io.document(args.comparison)
    io.require(io.pin(comparison['producer']['path']) == comparison['producer'], 'Comparison producer changed')
    for ref in comparison['archives']: io.require(large.pin(ref['path']) == ref, 'Comparison archive changed')
    for row in comparison['models']:
        for key in ('compiled','gltf'): io.require(io.pin(row[key]['path']) == row[key], 'Compared model evidence changed')
    data = read_demo(args.demo)
    before_inventory = manifest_inventory(data)
    replacements,selected = registration_plan(before_inventory,comparison)
    result,manifest_report = repair(data,replacements,parent['sha256'],selected[0]['manifest_sha256'])
    after_inventory = manifest_inventory(result)
    io.require(len(before_inventory) == len(after_inventory), 'Manifest occurrence count changed')
    for before,after in zip(before_inventory,after_inventory,strict=True):
        io.require(all(before[k] == after[k] for k in ('frame_index','command','tick','network_type','message_index'))
                   and after['paths'] == [replacements.get(p,p) for p in before['paths']],
                   'Each manifest path/ordinal and all unrelated registrations must be preserved')
    before_frames,after_frames = list(wire.frames(data)),list(wire.frames(result))
    io.require(len(before_frames) == len(after_frames), 'Frame count changed')
    changed = []
    for index,(before,after) in enumerate(zip(before_frames,after_frames,strict=True)):
        io.require(before[1:3] == after[1:3], 'Frame command/tick changed')
        if before[4] != after[4]:
            verify_changed_frame(before,after); changed.append(index)
    io.require(changed == manifest_report['changed_frames'] == [selected[0]['frame_index']],
               'Only selected header-referenced manifest frame may change')
    args.out.mkdir()
    candidate = args.out/'candidate.dem'
    with candidate.open('xb') as stream: io.require(stream.write(result) == len(result), 'Complete candidate write required')
    events = event_rows(args.demo)
    io.require(event_rows(candidate) == events, 'Game events changed')
    tools,commands = Toolset(),[]
    for command,extra in [('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])]:
        invocation = [str(tools.tool('demo-writer')),command,str(candidate),*extra]
        process = subprocess.run(invocation,capture_output=True,text=True,timeout=180)
        commands.append(dict(command=invocation,exit_code=process.returncode,stdout=process.stdout[-4000:],stderr=process.stderr[-4000:]))
        io.require(process.returncode == 0, 'Structural/full-packet verification failed')
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == parent and io.pin(args.comparison) == cr, 'Parent/comparison changed')
    report = dict(schema='current-window-precache-path-repair.v1',producer=io.pin(__file__),
        rewriter=io.pin(Path(repair.__code__.co_filename)),parent=parent,candidate=pin_demo(candidate),comparison=cr,
        toolset=tools.receipt(),mapping=comparison['mapping'],selected_manifest_occurrences=selected,
        manifest_repair=manifest_report,changed_frames=changed,resource_records_replaced=8,events_preserved=len(events),
        entity_and_recipe_packet_frames_byte_exact=True,all_other_manifest_ordinals_and_paths_preserved=True,
        commands=commands,original_source14055_assets_qualified=False,native_resolution_qualified=False,
        native_pose_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False)
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='') as stream: json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(path),candidate=report['candidate'],changed_frames=changed,events_preserved=len(events))))


if __name__ == '__main__': main()

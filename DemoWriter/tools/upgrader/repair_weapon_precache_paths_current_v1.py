"""Normalize registered obsolete weapon names using verified installed assets.

Entity fields, graph recipes, events and every manifest entry position remain
unchanged. This repairs registration paths, not renderer or pose correctness.
"""
import argparse
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire, event_rows, payload
from .weapon_model_resources_v1 import discover_counterparts, verify_payloads, registered_before_playback
from replace_resource_manifest_paths import repair, manifest_inventory


def registration_plan(records, mapping):
    replacements = {old.removesuffix('_c'):new.removesuffix('_c') for old,new in mapping.items()}
    io.require(replacements and all(old.startswith('phase2/weapons/') and old.endswith('_ag2.vmdl')
               and new == old.removeprefix('phase2/').removesuffix('_ag2.vmdl')+'.vmdl'
               for old,new in replacements.items()), 'Exact current weapon naming counterpart required')
    selected = [r for r in records if set(r['paths']) & replacements.keys()]
    io.require(selected and all(set(r['paths']) & replacements.keys() == replacements.keys() for r in selected),
               'Each changed manifest must carry the complete declared mapping')
    hashes = {r['manifest_sha256'] for r in selected}
    io.require(len(hashes) == 1 and all(r['command'] == 8 for r in selected),
               'One exact signon registration manifest required; other contexts need their own proof')
    return replacements, next(iter(hashes)), selected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('demo','availability-audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    parent = pin_demo(args.demo)
    availability_ref, availability = io.document(args.availability_audit)
    io.require(availability['demo'] == parent and availability['known_error_model_resource_checks_passed']
               and availability['unavailable_typed_model_matches'] == 0,
               'Current whole-demo typed handle/availability audit must bind the exact input')
    data = read_demo(args.demo)
    candidates,mapping,_ = discover_counterparts(data)
    io.require(set(candidates) == set(mapping), 'Every selected obsolete weapon needs a verified current counterpart')
    payloads = verify_payloads(mapping.values())
    io.require(payloads == availability['current_weapon_payloads'], 'Compiled assets differ from prior current audit')
    registered = registered_before_playback(data,mapping.values())
    before_inventory = manifest_inventory(data)
    replacements,manifest_hash,selected = registration_plan(before_inventory,mapping)
    result,wire_report = repair(data,replacements,parent['sha256'],manifest_hash)
    after_inventory = manifest_inventory(result)
    io.require(len(before_inventory) == len(after_inventory), 'Manifest occurrence count changed')
    replaced = 0
    for before,after in zip(before_inventory,after_inventory,strict=True):
        for key in ('frame_index','command','tick','network_type','message_index'):
            io.require(before[key] == after[key], 'Manifest scope/order changed')
        expected = [replacements.get(path,path) for path in before['paths']]
        io.require(after['paths'] == expected and len(before['paths']) == len(after['paths']),
                   'Each exact resource ordinal must remain bound to the intended path')
        replaced += sum(a != b for a,b in zip(before['paths'],after['paths'],strict=True))
    frames_before,frames_after = list(wire.frames(data)),list(wire.frames(result))
    io.require(len(frames_before) == len(frames_after), 'Demo frame count changed')
    changed = []
    for index,(before,after) in enumerate(zip(frames_before,frames_after,strict=True)):
        io.require(before[1:3] == after[1:3], 'Frame command or tick changed')
        if before[4] != after[4]:
            io.require(before[1]&~64 == 8, 'Only signon manifest frames may change')
            changed.append(index)
            old_fields,new_fields = list(wire.fields(payload(before))),list(wire.fields(payload(after)))
            io.require([raw for n,w,v,raw in old_fields if n != 3] ==
                       [raw for n,w,v,raw in new_fields if n != 3], 'Non-network signon envelope changed')
            old_stream = [v for n,w,v,raw in old_fields if n == 3 and w == 2]
            new_stream = [v for n,w,v,raw in new_fields if n == 3 and w == 2]
            io.require(len(old_stream) == len(new_stream) == 1, 'Unique signon stream required')
            old_messages,new_messages = list(wire.messages(old_stream[0])),list(wire.messages(new_stream[0]))
            io.require(len(old_messages) == len(new_messages), 'Network message count changed')
            for old,new in zip(old_messages,new_messages,strict=True):
                io.require(old[0] == new[0], 'Network message type/order changed')
                if old[2] != new[2]:
                    io.require(old[0] == 40, 'Only SpawnGroupLoad registration may change')
                    io.require([r for n,w,v,r in wire.fields(old[1]) if n != 20] ==
                               [r for n,w,v,r in wire.fields(new[1]) if n != 20],
                               'Spawn group data outside its manifest changed')
    io.require(changed == wire_report['changed_frames'] and replaced == len(replacements)*len(selected),
               'Exact manifest/frame replacement count required')
    tools = Toolset()
    args.out.mkdir()
    candidate = args.out/'candidate.dem'
    with candidate.open('xb') as stream:
        io.require(stream.write(result) == len(result), 'Complete candidate write required')
    events = event_rows(args.demo)
    io.require(event_rows(candidate) == events, 'Original game events changed')
    commands = []
    for command,extra in [('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])]:
        invocation = [str(tools.tool('demo-writer')),command,str(candidate),*extra]
        process = subprocess.run(invocation,capture_output=True,text=True,timeout=180)
        commands.append(dict(command=invocation,exit_code=process.returncode,
                             stdout=process.stdout[-4000:],stderr=process.stderr[-4000:]))
        io.require(process.returncode == 0, 'Structural/full-packet verification failed')
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == parent and io.pin(args.availability_audit) == availability_ref,
               'Canonical input or availability evidence changed')
    report = dict(schema='current-weapon-precache-path-repair.v1',producer=io.pin(__file__),
        rewriter=io.pin(Path(repair.__code__.co_filename)),parent=parent,candidate=pin_demo(candidate),
        availability_audit=availability_ref,toolset=tools.receipt(),compiled_payloads=payloads,
        current_registrations=registered,mapping=mapping,selected_manifest_occurrences=selected,
        manifest_repair=wire_report,manifest_occurrences=len(before_inventory),
        resource_records_replaced=replaced,changed_frames=changed,events_preserved=len(events),
        entity_and_recipe_packet_frames_byte_exact=True,all_other_manifest_ordinals_and_paths_preserved=True,
        obsolete_weapon_registrations_remaining=0,commands=commands,
        other_missing_resources_resolved=False,native_resolution_qualified=False,
        native_pose_qualified=False,conversion_qualified=False,promoted=False)
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path),candidate=report['candidate'],
                         resource_records_replaced=replaced,changed_frames=changed)))


if __name__ == '__main__':
    main()

"""Test whether an omitted respawn transition must survive to the next packet."""

import argparse
import json
import mmap
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import ABSENT, check_envelope, retire, schedule_row
from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import pack_tree
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire
from .network_anim_timing_v1 import decode
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .stream_entity_audit_v1 import write_query_groups


def carry_transition(transition, current, *, restart_incoming=False):
    """Retain the skipped outgoing branch and select an explicit incoming phase."""
    first, latest = decode(transition), decode(current)
    io.require(all(v['padding_bits'] < 8 and v['padding_value'] == 0 and not v['root']['records']
                   for v in (first, latest)), 'Ordinary unpadded weapon switch required')
    outgoing, incoming = first['root']['children']
    [current_incoming] = latest['root']['children']
    io.require(outgoing['key'] != incoming['key'] == current_incoming['key'],
               'One distinct retired branch and one bound incoming branch required')
    if restart_incoming:
        return transition
    root = latest['root']
    root['children'].insert(0,outgoing)
    return pack_tree(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('parent','logical-timing','native-plan','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--restart-incoming',action='store_true',
                        help='Publish the exact skipped first evaluation, including its earlier pistol clock')
    args = parser.parse_args()
    fresh_directory(args.out)
    build_ref, build = document(args.parent)
    proof_ref, proof = document(args.logical_timing)
    plan_ref, plan = document(args.native_plan)
    trace_ref, trace = document(build['trace']['path'])
    rejoin_ref, rejoin = document(proof['rejoin']['path'])
    io.require(proof['schema'] == 'round-respawn-logical-evaluations.2000948.v1' and trace_ref == build['trace']
               and rejoin_ref == proof['rejoin'] == trace['rejoin_proof']
               and rejoin['native_control'] == proof['native_control']
               and rejoin['source'] == proof['source'] == build['source'] == plan['source']
               and plan['candidate'] == build['output'] and pin_demo(build['output']['path']) == build['output'],
               'Exact whole-match diagnostic and source-evaluated skipped timing required')
    spawn, transition, second, published, restore = proof['rows']
    timeline = [r['tick'] for r in proof['rows']]
    io.require(timeline == list(range(timeline[0],timeline[0]+5))
               and [r['has_packet'] for r in proof['rows']] == [True,False,False,True,True]
               and spawn['mode'] == 'round_respawn_advance_retired_knife'
               and transition['mode'] == 'round_respawn_first_glock_evaluation'
               and all(r['phase'] == 'draw' for r in proof['rows'])
               and all(r['mode'] is None for r in (second,published,restore)),
               'Exactly two absent packets must straddle the first normal evaluation')
    path = Path(build['output']['path'])
    _, packet_labels = class_and_packet_index(path)
    io.require([t in packet_labels for t in timeline] == [True,False,False,True,True],
               'Parent entity publication pattern differs from the source proof')
    source_rows = {r['tick']:r for r in rejoin['rows']}
    io.require(all(source_rows[r['tick']]['hex'] == r['hex'] for r in (spawn,published,restore)),
               'Candidate graph timing does not match the source bridge')
    first, carried, reset = [bytes.fromhex(r['hex']) for r in (transition,published,restore)]
    modified = carry_transition(first,carried,restart_incoming=args.restart_incoming)
    actor = rejoin['pawn']
    cls, field = timing_field(path)
    entity, serial = actor['pawn'], actor['pawn_wire'] >> 14
    assert actor['pawn_wire'] & 16383 == entity
    identity = (entity,cls,serial)
    ticks = [published['tick'],restore['tick']]
    wanted = {ticks[0]:modified,ticks[1]:reset}
    args.out.mkdir()
    schedule = args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=[
        schedule_row(t,(identity,tuple(field)),('u32',len(payload))) for t,payload in wanted.items()
    ]+[
        schedule_row(t,(identity,(*field,i)),('u32',byte))
        for t,payload in wanted.items() for i,byte in enumerate(payload)
    ])),encoding='utf8')
    query = args.out/'verify.jsonl'
    length = max(len(modified),len(reset),len(carried))
    with query.open('x',encoding='utf8') as stream:
        write_query_groups(stream,(dict(tick=t,entity_id=entity,serial=serial,class_id=cls,
            field_paths=[field]+[field+[i] for i in range(length)]) for t in ticks))

    def audit(demo,payloads):
        command = [build['resident_auditor']['path'],str(demo),str(query)]
        result = subprocess.run(command,check=True,capture_output=True,text=True,timeout=180)
        actual = {}
        for line in result.stdout.splitlines():
            row = json.loads(line)
            io.require((row['entity_id'],row['class_id'],row['serial']) == identity,'Unexpected resident identity')
            actual[row['tick'],tuple(row['field_path'])] = row['value']
        expected = {}
        for tick,payload in payloads.items():
            expected[tick,tuple(field)] = f'U32({len(payload)})'
            for i in range(length):
                expected[tick,(*field,i)] = f'U32({payload[i]})' if i < len(payload) else ABSENT
        io.require(actual == expected,'Complete resident vector differs')

    audit(path,{ticks[0]:carried,ticks[1]:reset})
    output = args.out/'diagnostic.dem'
    subprocess.run([build['writer']['path'],'--replace-existing-delta-writes','--allow-create-writes',
                   str(path),str(schedule),str(output)],check=True,capture_output=True,text=True,timeout=180)
    audit(output,wanted)
    changed, count = check_envelope(path,output,ticks[0])
    with (path.open('rb') as af, output.open('rb') as bf,
          mmap.mmap(af.fileno(),0,access=mmap.ACCESS_READ) as a,
          mmap.mmap(bf.fileno(),0,access=mmap.ACCESS_READ) as b):
        changed_labels = [x[2] for x,y in zip(wire.frames(a),wire.frames(b),strict=True) if x[4] != y[4]]
    io.require(changed == len(ticks) and changed_labels == ticks and count == build['frame_count'],
               'Timing probe must change only the first publication and immediate restoration')
    tools = Toolset()
    done = subprocess.run([str(tools.tool('demo-writer')),'roundtrip','--limit','100000000',
                           '--include-full-packets',str(output)],check=True,capture_output=True,timeout=180)
    (args.out/'roundtrip.log').write_bytes(done.stdout+done.stderr)
    tools.check_unchanged()
    retire(query,args.out)
    candidate = pin_demo(output)
    receipt = dump(args.out/'build.json',dict(schema='round-respawn-publication-probe.2000948.v1',
        producer=io.pin(__file__),parent=build_ref,logical_timing=proof_ref,candidate=candidate,
        omitted_ticks=timeline[1:3],changed_packets=ticks,restart_incoming=args.restart_incoming,
        before=carried.hex(),after=modified.hex(),restore=reset.hex(),only_pawn_timing_written=True,
        frame_count=count,promoted=False))
    print(receipt)
    print(dump(args.out/'native-plan.json',dict(plan,candidate=candidate,publication_probe=receipt,base_plan=plan_ref)))


if __name__ == '__main__':
    main()

"""Build a paired timing-only diagnostic from the verified older SSG 08 window."""

import argparse
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import apply_timeline
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import Lifetimes
from .compare_ssg08_graph_variants_2000948_v1 import retag
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .network_anim_timing_v1 import decode, encode
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field


LABELS = (16100,16209,16306,16320)
MODES = ('legacy-child','stock-child','root')
POSE_LIMIT = .10


def half_cycle(hex_value, *, root_only):
    tree = decode(bytes.fromhex(hex_value))
    root = tree['root']
    node = root if root_only else root['children'][0]['node']
    for field in ('a','b'):
        io.require(node[field]['code_u8'] == 0,'Only normalized unqualified timing fractions may move')
        node[field]['fraction_u16'] ^= 0x8000
    return encode(tree).hex()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('parent','native-parent-plan','out'):
        parser.add_argument('--'+field,type=Path,required=True)
    parser.add_argument('--mode',choices=MODES,required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    parent_ref, parent = document(args.parent)
    plan_ref, plan = document(args.native_parent_plan)
    trace_ref, trace = document(parent['trace']['path'])
    proof_ref, proof = document(trace['proof']['path'])
    io.require(trace_ref == parent['trace'] and proof_ref == trace['proof'] and proof['exact_after_key_remap'] and
               plan['candidate'] == parent['output'] and plan['ssg08_timing_probe'] == parent_ref and
               parent['original_events_unchanged'] and not parent['body_recipes_changed'] and
               not parent['models_changed'] and all(pin_demo(parent[name]['path']) == parent[name]
                    for name in ('source','base','output')), 'Exact retained bounded legacy probe required')
    stock, legacy = proof['stock_branch']['node_key'], proof['legacy_branch']['node_key']
    entry, = trace['actors']
    actor_ref, actor = document(entry['trace']['path'])
    io.require(actor_ref == entry['trace'] and actor['actor']['pawn'] == 814 and
               parent['observed_built_actor_ticks'] == len(actor['recipes']) == 561,
               'The source-confirmed SSG 08 window is required')
    targets = {t for label in LABELS for t in range(label-8,label+3)}
    records = []
    witnesses = []
    root_only = args.mode == 'root'
    for row in actor['recipes']:
        tick = row['tick']
        intended = retag(row['hex'],legacy,stock) if args.mode == 'stock-child' else row['hex']
        edited = half_cycle(intended,root_only=root_only) if tick in targets else intended
        if tick in targets:
            io.require(half_cycle(edited,root_only=root_only) == intended,
                       'Only the two selected time fractions may change')
        records.append(dict(row,hex=edited))
        if tick in LABELS:
            witnesses.append(dict(tick=tick,control=intended,edited=edited,state=row['state'],timestamp=row['timestamp']))
    io.require(targets <= {row['tick'] for row in records},'Each perturbation must be within the source hold')

    support = args.out.with_name(args.out.name+'-inputs')
    fresh_directory(support).mkdir()
    variant = dict(trace,actors=[dict(entry,trace=dump(support/'actor.json',dict(actor,recipes=records)))],
        producer=io.pin(__file__),mode=args.mode,legacy_probe=parent_ref,counterfactual_only=True,
        native_parent_plan=plan_ref,sample_labels=list(LABELS),changed_time_labels=len(targets),
        critical_cache_position_difference=POSE_LIMIT,changed_label_witnesses=witnesses)
    variant_ref = dump(support/'trace.json',variant)
    tools = Toolset()
    base = parent['base']
    classes, labels = class_and_packet_index(base['path'])
    pc, timing = timing_field(base['path'])
    _, old = document(trace['original']['path'])
    sig_ref, signals = document(old['signals']['path'])
    handle = records[0]['handle']
    ticks = list(range(records[0]['tick'],records[-1]['tick']+2))
    io.require(sig_ref == old['signals'] and set(ticks) <= set(labels) and
               not set(ticks) & set(signals['checkpoints']) and 0 in signals['checkpoints'],
               'Source packet and checkpoint extent differs')
    bounded = dict(observed_ticks=ticks,checkpoints=[0],
                   weapon_generations={str(handle):signals['weapon_generations'][str(handle)]})
    life = Lifetimes(json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),base['path']],
                                                       timeout=120)))
    apply_timeline(args.out,trace_pin=variant_ref,trace=variant,signals=bounded,base=base,writer=parent['writer'],
        resident_auditor=parent['resident_auditor'],schema_reader=parent['schema_reader'],
        external_receipt=parent['external_base_receipt'],tools=tools,classes=classes,pawn_class=pc,
        timing_path=timing,lifetimes=life)
    build_ref, build = document(args.out/'pilot.json')
    io.require(build['original_event_count'] == parent['original_event_count'] and
               build['complete_observed_vectors_verified'] == parent['complete_observed_vectors_verified'],
               'Sensitivity probe alters the verified scope')
    result = subprocess.run([str(tools.tool('demo-writer')),'roundtrip','--limit','100000000',
                 '--include-full-packets',build['output']['path']],capture_output=True,check=True,timeout=180)
    (args.out/'roundtrip.log').write_bytes(result.stdout+result.stderr)
    print(dump(support/'native-plan.json',dict(plan,candidate=build['output'],ssg08_timing_probe=build_ref,
                                               clock_sensitivity=variant_ref)),flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

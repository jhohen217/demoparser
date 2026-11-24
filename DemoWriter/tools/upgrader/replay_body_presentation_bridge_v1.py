"""Rebuild the verified stock-inspect to movement-render presentation chain."""

import json
from pathlib import Path
import subprocess

from . import build_legacy_stock_selector_returns_v1 as paired
from . import build_legacy_stock_switch_selectors_v1 as grouped
from . import build_legacy_weapon_selection_diagnostic_v1 as selectors
from . import restore_movement_render_gate_v1 as render
from .apply_bounded_timing_timeline_v1 import check_envelope, retire
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .replay_current_body_chain_v1 import COMPACT_WRITER, checked_writer, read_retained, same_demo


SCHEMA = 'verified-body-presentation-bridge.v1'
FIELDS = {'schema', 'lineage', 'stock_inspect', 'stock_input', 'rifle_bank_schedule', 'rifle_mask_schedule'}
ROLES = ('inspect', 'selector_families', 'paired_returns', 'rifle_bank', 'rifle_mask')


def checked_inputs(source, plan_ref, render_ref):
    plan = read_retained(plan_ref)
    io.require(plan.get('schema') == SCHEMA and plan.keys() == FIELDS,
               'Verified body-to-presentation bridge plan required')
    lineage = read_retained(plan['lineage'])
    sections = lineage['steps']
    io.require(lineage['schema'] == 'independent-body-to-presentation-lineage.v1'
               and lineage['source'] == source and lineage['render_gate'] == render_ref
               and tuple(step['role'] for step in sections) == ROLES,
               'Bridge must follow the original body and movement-render lineage')
    inspect = read_retained(plan['stock_inspect'])
    stock = plan['stock_input']
    io.require(inspect['schema'] == 'exact-stock-inspect-rebind.v1'
               and inspect['lineage'] == plan['lineage'] and inspect['source'] == source
               and inspect['matches'] is True and inspect['original_inspect'] == sections[0]['receipt']
               and inspect['output'] == sections[0]['output'] and same_demo(stock, inspect['output'])
               and pin_demo(stock['path']) == stock,
               'Exact rebuilt stock-inspect checkpoint required')
    result = read_retained(inspect['result'])
    io.require(result['source'] == source and same_demo(result['receiver'], sections[0]['input'])
               and same_demo(result['output'], stock) and result['events'] > 0,
               'Rebuilt stock-inspect receipt does not bind the bridge input')
    stages = [read_retained(section['receipt']) for section in sections[1:]]
    prior = sections[0]['output']
    for stage, step in zip(stages, sections[1:], strict=True):
        io.require(stage['source'] == source and stage['parent'] == step['input'] == prior
                   and stage['candidate'] == step['output'] and stage['source_events'] == result['events'],
                   'Each bridge stage must bind the previous exact demo and original events')
        prior = stage['candidate']
    marker = read_retained(render_ref)
    io.require(marker['source'] == source and marker['input'] == prior
               and marker['events_preserved'] == result['events'] and marker['native_playback_qualified'] is True,
               'Rifle repair must reach the verified render-gate input')
    return plan, stages, marker


def apply_selectors(receiver, expected, prepare, keys, out):
    saved = read_retained(expected['plan'])
    references = [saved[key] for key in keys]
    for ref in references:
        read_retained(ref)
    derived, events = prepare(*(Path(ref['path']) for ref in references))
    io.require(json.loads(json.dumps(derived)) == saved and same_demo(receiver, derived['parent'])
               and len(events) == expected['source_events'],
               'Source-derived selector plan differs from the verified bridge')
    out.mkdir()
    target = out/'candidate.dem'
    data, edited, skipped = selectors.build(read_demo(receiver['path']), derived['origin'], derived['scopes'])
    io.require(not skipped and edited == expected['edited_selections'],
               'Selector publication differs from the exact source command list')
    with target.open('xb') as stream:
        stream.write(data)
    del data
    output = pin_demo(target)
    io.require(same_demo(output, expected['candidate']), 'Rebuilt selectors differ from native-tested bytes')
    grouped.check_packet_changes(receiver['path'], target, derived, edited)
    return output, dict(plan=expected['plan'], edited_selections=len(edited))


def apply_rifle(receiver, expected, schedule_ref, original_schedule, out):
    schedule = read_retained(schedule_ref)
    io.require(schedule_ref | {'path': original_schedule['path']} == original_schedule
               and same_demo(receiver, expected['parent']),
               'Exact regenerated rifle schedule and receiver required')
    ticks = {row['tick'] for row in schedule['writes']}
    writer = checked_writer(expected['writer'], COMPACT_WRITER)
    out.mkdir()
    target = out/'candidate.dem'
    with (out/'writer.log').open('xb') as log:
        subprocess.run([writer, '--replace-existing-delta-writes', receiver['path'], schedule_ref['path'], target],
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
    output = pin_demo(target)
    io.require(same_demo(output, expected['candidate']),
               'Rebuilt rifle payload differs from the native-tested bytes')
    changed, _ = check_envelope(receiver['path'], target, min(ticks), ordinary_ticks=ticks)
    io.require(changed == expected['changed_ordinary_packets'] and io.pin(schedule_ref['path']) == schedule_ref,
               'Verified rifle packet envelope or schedule changed')
    return output, dict(schedule=schedule_ref, changed_packets=changed)


def rebuild(source, plan_ref, render_ref, out):
    fresh_directory(out)
    plan, stages, marker = checked_inputs(source, plan_ref, render_ref)
    first, reverse, bank, mask = stages
    steps = (
        ('selector-families', apply_selectors,
         (first, grouped.prepare, ('stock_build', 'reference_build', 'native_comparison'))),
        ('paired-returns', apply_selectors,
         (reverse, paired.prepare, ('grouped_build', 'paired_build', 'phase_proof'))),
        ('rifle-bank', apply_rifle, (bank, plan['rifle_bank_schedule'], bank['schedule'])),
        ('rifle-mask', apply_rifle, (mask, plan['rifle_mask_schedule'], mask['emitted_schedule'])),
    )
    out.mkdir()
    receiver = plan['stock_input']
    inputs = [out/role/'candidate.dem' for role, _, _ in steps]
    render_output = out/'render-gate/candidate.dem'
    completed = False
    try:
        proofs = {}
        for role, apply, arguments in steps:
            output, proof = apply(receiver, *arguments, out/role)
            proofs[role] = dict(input=receiver, output=output, **proof)
            if receiver != plan['stock_input']:
                retire(Path(receiver['path']), out)
            receiver = output
        native = marker['native_playback']
        reference = marker['reference']
        io.require(pin_demo(reference['path']) == reference, 'Movement-render reference changed')
        gate_ref, output = render.build(Path(source['path']), Path(receiver['path']), Path(reference['path']),
                                        render_output.parent, tuple(Path(native[key]['path']) for key in ('report', 'plan')))
        gate = read_retained(gate_ref)
        io.require(same_demo(output, marker['output']) and gate['native_playback'] == native
                   and gate['events_preserved'] == marker['events_preserved'],
                   'Rebuilt movement-render checkpoint differs from the verified bytes')
        io.require(pin_demo(source['path']) == source and pin_demo(plan['stock_input']['path']) == plan['stock_input']
                   and all(io.pin(ref['path']) == ref for ref in (plan_ref, render_ref, plan['lineage'], plan['stock_inspect'])),
                   'A bridge input changed during reconstruction')
        retire(Path(receiver['path']), out)
        receipt = dump(out/'bridge-receipt.json', dict(schema='body-presentation-bridge.v1',
            producer=io.pin(__file__), plan=plan_ref, source=source, stock_input=plan['stock_input'],
            stages=proofs, render_gate=gate_ref, output=output, events_preserved=marker['events_preserved'],
            intermediate_demos_retired=True, frames_saved=0, conversion_qualified=False, promoted=False))
        completed = True
        return receipt, gate_ref, output
    finally:
        if not completed:
            for path in (*inputs, render_output):
                if path.is_file():
                    retire(path, out)

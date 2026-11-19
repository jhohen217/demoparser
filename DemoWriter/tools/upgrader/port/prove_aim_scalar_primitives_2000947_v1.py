"""Bind the modeled Aim updater and blend primitives to installed code.

All non-PC-relative bytes and internal branch destinations must agree. Named
RTTI, classifier edges and both recovery-duration literals are checked too.
This establishes primitive equivalence conditional on the source event flags;
it does not evaluate the animation graph or qualify pose-cache history.
"""
import json
from pathlib import Path

import capstone

from . import port_client_static as static
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_capture_2000939.locate_task_readers_2000946_v1 import candidates


def main():
    out = io.SCRATCH/'aim-scalar-primitives-2000947-v1.json'
    io.require(not out.exists(), 'Fresh primitive evidence required')
    ref, prior = io.document(io.SCRATCH/'aim-lifecycle-curves-2000943-v1/blend-static-inputs.json')
    update_ref, updates = io.document(prior['update_state']['path'])
    rtti_ref, rtti = io.document(prior['prior_rtti']['path'])
    io.require(update_ref == prior['update_state'] and rtti_ref == prior['prior_rtti'],
               'Exact previous primitive evidence required')
    classifier_ref, classifier = io.document(io.SCRATCH/'current-aim-classifier-equivalence-2000947-v1.json')
    image = static.Image(classifier['client']['path'], classifier['client']['sha256'])
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); decoder.detail = True
    functions, targets = [], {}
    for part in updates+prior['routines']:
        raw = bytes.fromhex(part.get('bytes_hex') or ''.join(i['bytes'] for i in part['instructions']))
        match, = candidates(image, dict(bytes=raw.hex()))
        before = list(decoder.disasm(raw, int(part['start'], 16)))
        start = int(match['rva'], 16); after = image.linear(start, start+len(raw))
        io.require(len(before) == len(after) and sum(i.size for i in before) == len(raw),
                   'Exact complete primitive instruction layout required')
        targets[int(part['start'], 16)] = start
        functions.append(dict(name=part['name'], old_start=part['start'], start=hex(start),
                              bytes=match['bytes'], before=before, after=after))
    old_classifier_ref, old_classifier = io.document(classifier['old_profile']['path'])
    io.require(old_classifier_ref == classifier['old_profile'], 'Exact classifier source required')
    classifier_current = next(w for w in classifier['current_witnesses'] if w['name']=='native_category_type_lookup')
    targets[int(old_classifier['witnesses'][0]['rva'], 16)] = int(classifier_current['rva'], 16)
    edges, constants = [], []
    for function in functions:
        old_start, start = int(function['old_start'], 16), int(function['start'], 16)
        for before, after in zip(function['before'], function['after']):
            io.require(before.address-old_start == after.address-image.base-start
                       and static.norm(image, before) == static.norm(image, after),
                       'Primitive member, immediate or instruction changed')
            if before.group(capstone.CS_GRP_JUMP):
                io.require(before.operands[0].imm-old_start == after.operands[0].imm-image.base-start,
                           'Primitive internal branch destination changed')
            if before.group(capstone.CS_GRP_CALL) and before.operands[0].type==capstone.x86.X86_OP_IMM:
                old_target = before.operands[0].imm
                if old_target in targets:
                    io.require(after.operands[0].imm-image.base == targets[old_target], 'Primitive call edge changed')
                    edges.append(dict(function=function['name'], site=hex(after.address-image.base),
                                      old_target=hex(old_target), target=hex(targets[old_target])))
            old_rips = [before.address+before.size+o.mem.disp for o in before.operands
                        if o.type==capstone.x86.X86_OP_MEM and o.mem.base==capstone.x86.X86_REG_RIP]
            for old_rip, current_rip in zip(old_rips, static.rip_targets(image, after)):
                for literal in prior['constants']:
                    if old_rip == int(literal['rva'], 16):
                        io.require(image.read(current_rip, 4).hex()==literal['bytes_hex'], 'Recovery duration changed')
                        constants.append(dict(name=literal['name'], rva=hex(current_rip), bytes=literal['bytes_hex']))
    io.require({r['name'] for r in constants} == {r['name'] for r in prior['constants']},
               'Both recovery duration references required')
    node, = [r for r in rtti['classes'] if r['name']=='CNmAimCSNode']
    update = next(r for r in functions if r['name']=='AimNodeUpdate')
    slot, = [r['slot'] for r in node['slots'] if r['rva']==update['old_start']]
    table, = static.Porter(image, image).rtti_find(image, 'vtable', '.?AVCNmAimCSNode@@', 0, 0)
    io.require(image.u64(table+slot*8)-image.base == int(update['start'], 16), 'Named native updater slot differs')
    io.require({r['function'] for r in edges} >= {'AimNodeUpdate', 'AimNodeUpdateState'},
               'Updater/state/primitive linkage required')
    for function in functions:
        function['instructions'] = [static.row(image, i) for i in function.pop('after')]
        function.pop('before')
    report = dict(schema='current-aim-scalar-primitive-equivalence.2000947.v1', producer=io.pin(__file__),
                  previous_primitives=ref, previous_updates=update_ref, previous_rtti=rtti_ref,
                  current_classifier=classifier_ref, client=io.pin(image.path), functions=functions,
                  named_update_slot=slot, named_update_vtable=hex(table), checked_call_edges=edges,
                  checked_constants=constants, native_execution=False, pose_cache_history_qualified=False,
                  conditional_on_source_event_inputs=True, conversion_qualified=False)
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(report, stream, indent=2); stream.write('\n')
    print(json.dumps(dict(report=io.pin(out), functions=len(functions), checked_edges=len(edges))))


if __name__ == '__main__':
    main()

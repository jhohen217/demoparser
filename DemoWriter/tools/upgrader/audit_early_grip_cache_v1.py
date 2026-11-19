"""Retain native cache state and the installed earlier-entry cache branch.

A legacy reference-pose cache is not animated history. The source hand flag
can skip the task's cached-blend block during the first extended update; the
new candidate must still independently prove its actual cache initialization.
"""
import json
from pathlib import Path

import capstone

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .port import port_client_static as static


def main():
    out = io.SCRATCH/'earlier-grip-cache-qualification-2000947-v1.audit.json'
    io.require(not out.exists(), 'Fresh cache audit required')
    reports, observed = [], {}
    for kind, labels in (('candidate', [427,428,429,449,450,451]), ('control', [1086,1087,1088])):
        ref, native = document(io.SCRATCH/f'earlier-grip-cache-qualification-2000947-v1-{kind}/result.json')
        io.require(native['process_exit_code']==0 and not native['failures'] and
            all(native[k] for k in ('owned_process_closed','source_unchanged','runtime_unchanged',
                                   'fps_limit_controls_restored','alias_removed')),
            'Successful restored native session required')
        io.require([s['actual_paused_console_label'] for s in native['samples']]==labels,
                   'Every exact requested paused label required')
        rows = []
        for sample in native['samples']:
            actor, = sample['actors']; cache = actor['task_pose_cache']
            io.require(cache['two_pass_equal'] and cache['same_tick_time'] and cache['cache_zero_present'],
                       'Paired actual cache0 required')
            group, = [g for g in cache['groups'] if g['cache_id']==0]
            pose, = [p for p in group['poses'] if p['primary_skeleton']]
            io.require(pose['bone_count']==75 and pose['local']['count']==75,
                       'Complete primary cache pose required')
            rows.append(dict(label=sample['actual_paused_console_label'],
                recipe_version=actor['task_serialization_context']['recipe_version'],
                local_equals_reference=pose['local_equals_reference'],
                local_sha256=pose['local']['sha256'], reference_sha256=pose['reference']['sha256'],
                different_reference_bones=pose['different_reference_bones']))
        reports.append(ref); observed[kind]=rows
    io.require(all(r['local_equals_reference'] for r in observed['candidate'][:4])
               and all(not r['local_equals_reference'] for r in observed['candidate'][4:]),
               'Retain the actual legacy-reference to extended-animated transition')
    _, proof = io.document(io.SCRATCH/'c1-forced-grip-history-2000947-v1/result.json')
    entry, = [r for r in proof['newly_known_scalar_rows'] if r['tick']==428]
    io.require(entry['source_inputs']['fields']['member94.raw1']==1, 'Source-derived earlier-entry hand flag required')
    image = static.Image(io.GAME/'csgo/bin/win64/client.dll',
        '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE')
    table, = static.Porter(image,image).rtti_find(image,'vtable','.?AVCNmAimCSTask@@',0,0)
    io.require(image.u64(table+2*8)-image.base==0x703f80, 'Named Aim task execution binding required')
    items, external = static.cfg(image,0x703f80); by_rva={i.address-image.base:i for i in items}
    io.require(not external, 'Complete bounded task control flow required')
    expected={0x70411f:('cmp','byte ptr [rbx + 0x94], 0'),
        0x704126:('jne','0x180704286'),0x70443b:('movzx','edx, byte ptr [rbx + 0x70]'),
        0x70443f:('cmp','dl, 0x40'),0x704442:('jae','0x180704458'),
        0x704448:('call','0x1812f0050'),0x70444d:('mov','rdx, r15'),
        0x704450:('mov','rcx, rax'),0x704453:('call','0x1812ef2e0')}
    for at, pair in expected.items():
        instruction=by_rva[at]
        io.require((instruction.mnemonic,instruction.op_str)==pair,'Cache branch/copy witness changed')
    pending=[0x704286]; reachable=set()
    while pending:
        at=pending.pop()
        if at in reachable:continue
        io.require(at in by_rva, 'Branch successor outside complete task CFG')
        reachable.add(at); instruction=by_rva[at]
        if instruction.group(capstone.CS_GRP_RET):continue
        if instruction.group(capstone.CS_GRP_JUMP):
            pending.append(instruction.operands[0].imm-image.base)
            if instruction.mnemonic=='jmp':continue
        pending.append(at+instruction.size)
    io.require(not any(0x70412c<=at<0x704286 for at in reachable)
               and 0x704453 in reachable,'Source-flag edge must skip cached blend and reach the cache-copy call')
    result=dict(schema='earlier-source-grip-cache-qualification-diagnostic.v1',producer=io.pin(__file__),
        observations=reports,actual_cache_rows=observed,client=io.pin(image.path),
        named_task_vtable=hex(table),task_cfg=[static.row(image,i) for i in items],
        source_entry_flag=entry['source_inputs']['fields']['member94.raw1'],
        source_hand_flag_skips_cached_blend_block=True,cache_copy_call_reachable=True,
        legacy_cache_animated_before450=False,new_insertion_cache_initialization_qualified=False,
        next='Build source-proven earlier fields,then verify the new entry and actual cache contents natively.',
        graph_reset_inferred=False,conversion_qualified=False)
    with out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(out),legacy_cache_animated=False,source_flag_skips_cached_blend=True)))


if __name__=='__main__':main()

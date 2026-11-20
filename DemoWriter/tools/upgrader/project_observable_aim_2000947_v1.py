"""Recover grip outputs from a known switch or a settled knife context class."""
import argparse
from collections import Counter
import json
from pathlib import Path

import capstone
from capstone.x86 import X86_OP_MEM

from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_continuous_aim_cache_v1 import plan_actor
from .port import port_client_static as static
from .project_continuous_body_aim_v1 import Projection, io, pinned_document
from .source_body_history_admission_v1 import settling_updates


POLICY = 'known-grip-switch-and-settled-knife-subtype.2000947.v1'
BRIDGE_POLICY = 'known-grip-switch-and-knife-draw-continuity.2000947.v2'
DRAW_RULE = 'outgoing_knife_subtype_equivalence'
STATE = frozenset(('action', 'context', 'grip', 'hand', 'recovery'))


def knife_subtype_witness(client):
    image = static.Image(Path(client['path']), client['sha256'])
    table, = static.Porter(image, image).rtti_find(image, 'vtable', '.?AVCNmAimCSTask@@', 0, 0)
    io.require(image.u64(table+16)-image.base == 0x703f80, 'Installed Aim execution function differs')

    def instructions(entry):
        data, external = static.cfg(image, entry)
        io.require(not external, 'Bounded registered task body required')
        return {i.address-image.base: i for i in data}

    settings = instructions(0x6fe2e0)
    choices = {0x6fe41b: (0x6fe417, 'sil, 3', True),
               0x6febe0: (0x6febdc, 'sil, 2', True),
               0x6fed2b: (0x6fed27, 'sil, 1', False)}
    paths = set()
    pending = [0x6fe2e0]
    while pending:
        at = pending.pop()
        if at in paths:
            continue
        ins = settings[at]
        paths.add(at)
        if ins.group(capstone.CS_GRP_RET):
            continue
        if at in choices:
            test, operands, take = choices[at]
            io.require(ins.mnemonic == 'jne' and settings[test].op_str == operands
                       and settings[test].mnemonic == 'cmp', 'Knife category split changed')
            pending.append(ins.operands[0].imm-image.base if take else at+ins.size)
            continue
        if ins.group(capstone.CS_GRP_JUMP):
            pending.append(ins.operands[0].imm-image.base)
            if ins.mnemonic == 'jmp':
                continue
        pending.append(at+ins.size)
    io.require(0x6fed2b in paths and 0x6fe301 in paths and settings[0x6fe301].op_str == 'edi, r8b',
               'Exact category-1 settings path required')
    aliases = {'rdi', 'edi', 'di', 'dil'}
    uses = [at for at in paths if any(settings[at].reg_name(reg) in aliases
            for reg in settings[at].regs_access()[0])]
    io.require(uses == [0x6fe2e9], 'Category-1 settings now consume the inherited subtype')

    execute = instructions(0x703f80)
    expected = {0x704037: ('movzx', 'r8d, byte ptr [rbx + 0x98]'),
                0x70405c: ('call', '0x1806fe2e0'),
                0x704061: ('movzx', 'edx, byte ptr [rbx + 0x95]'),
                0x704068: ('cmp', 'dl, byte ptr [rbx + 0x97]'),
                0x704070: ('movzx', 'eax, byte ptr [rbx + 0x98]'),
                0x704077: ('cmp', 'byte ptr [rbx + 0x96], al'),
                0x70407d: ('je', '0x1807040b8'),
                0x704090: ('movzx', 'r8d, byte ptr [rbx + 0x96]'),
                0x70409e: ('call', '0x1806fe2e0')}
    for at, (name, operands) in expected.items():
        io.require(at in execute and (execute[at].mnemonic, execute[at].op_str) == (name, operands),
                   f'Aim context input changed at {at:#x}')
    checked = (0x703f80, 0x708210, 0x700b40, 0x7001f0, 0x7011c0, 0x6ffd60, 0x6ffb40, 0x6ff520, 0x12f0400)
    reads = []
    for entry in checked:
        for at, ins in instructions(entry).items():
            if any(op.type == X86_OP_MEM and ins.reg_name(op.mem.base) not in ('rsp', 'rbp', 'r11') and
                   any(op.mem.disp <= target < op.mem.disp+op.size for target in (0x96, 0x98))
                   for op in ins.operands):
                reads.append(at)
    io.require(sorted(reads) == [0x704037, 0x704070, 0x704077, 0x704090],
               'Unexpected direct task subtype access')
    return dict(client=client, category=1, settings_rva='0x6fe2e0', settings_path_instructions=len(paths),
                context_reads=[static.row(image, execute[a]) for a in sorted(expected)],
                direct_reader_scope=[hex(v) for v in checked], canonical_subtype=0,
                exact_original_subtype_inferred=False, full_native_pose_equivalence_qualified=False)


class ObservableProjection(Projection):
    def __init__(self, *args, bridge_knife_draws=False):
        super().__init__(*args)
        self.witness = knife_subtype_witness(self.contexts.client)
        self.dependencies.extend([io.pin(__file__), io.pin(Path(Projection.actor_rows.__code__.co_filename))])
        self.gaps = {}
        self.recovered = {}
        self.bridge_knife_draws = bridge_knife_draws

    def actor_rows(self, pawn, raw, *, observe=None):
        candidate = {}
        notes = {}
        gap_counts = Counter()
        stable_knife_updates = 0
        previous_context = None
        grip_known_from_switch = False
        outgoing_knife = None
        previous_settled_knife = False
        required = 2*settling_updates(self.settings['transition_seconds'], self.interval)+2

        def check(label, *, action, reason, **metadata):
            nonlocal stable_knife_updates, previous_context, grip_known_from_switch
            nonlocal outgoing_knife, previous_settled_knife
            if observe is not None:
                observe(label, action=action, reason=reason, **metadata)
            if reason is not None or metadata['starts_run']:
                stable_knife_updates, previous_context, grip_known_from_switch = 0, None, False
                outgoing_knife, previous_settled_knife = None, False
            if reason is not None:
                gap_counts[reason] += 1
                return
            fields = metadata['proposed']
            missing = STATE.difference(metadata['known'])
            if missing:
                gap_counts['+'.join(sorted(missing))] += 1
            context = (fields['member97.raw3'], fields['member98.raw5']) if 'context' not in missing else None
            # This is a forced change from category 1, even if the old subtype
            # was never observable. The incoming alpha is reset on every path.
            # Keep the outgoing proof only while the exact new context persists.
            if outgoing_knife != context:
                outgoing_knife = None
            if self.bridge_knife_draws and previous_settled_knife and context is not None and context[0] != 1:
                outgoing_knife = context
            previous_settled_knife = False
            if previous_context is not None and context is not None and previous_context != context:
                # An exact known current context becomes the saved previous
                # context, and the new incoming blend always starts at zero.
                grip_known_from_switch = True
            previous_context = context
            category = fields['member97.raw3']
            is_sticky_knife = (metadata['categories'] == {1} and category == 1 and
                              self.contexts.get(action['weapon'], previous={'category': 1, 'type': 0})['type'] == 0 and
                              self.contexts.get(action['weapon'], previous={'category': 1, 'type': 31})['type'] == 31)
            stable_knife_updates = stable_knife_updates+1 if is_sticky_knife else 0
            if category != metadata['original']['member97.raw3']:
                return
            if missing == {'grip'} and grip_known_from_switch:
                role = 'known_previous_context_switch'
            elif missing == {'context', 'grip'} and stable_knife_updates >= required:
                # Each possible retained subtype has a settled current/previous
                # pair equal to itself. Preserve equality and use the proven
                # subtype-independent knife settings. Do not feed this byte
                # back into the private state model.
                fields = dict(fields, **{'member98.raw5': 0, 'member95.raw3': 1,
                                         'member96.raw5': 0, 'member90.raw8': 0})
                role = 'settled_knife_subtype_equivalence'
                io.require(metadata['proposed']['member90.raw8'] == 0 and
                           metadata['proposed']['member95.raw3'] == 1 and
                           metadata['proposed']['member96.raw5'] == metadata['proposed']['member98.raw5'],
                           'Modeled grip must itself be settled at the canonical row')
                previous_settled_knife = True
            elif missing == {'grip'} and outgoing_knife is not None and fields['member95.raw3'] == 1:
                # Different categories already force the old-settings branch.
                # The saved knife subtype can be represented canonically while
                # the incoming category, subtype and elapsed alpha stay exact.
                fields = dict(fields, **{'member96.raw5': 0})
                role = DRAW_RULE
            else:
                return
            candidate[label] = dict(metadata['record'], fields=fields)
            notes[label] = role

        original = super().actor_rows(pawn, raw, observe=check)
        io.require(not original.keys() & candidate.keys(), 'Expanded rules may only fill old gaps')
        self.gaps[pawn] = dict(gap_counts)
        self.recovered[pawn] = notes
        return dict(sorted((original | candidate).items()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('prior-plan', 'action-trace', 'history-plan', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--bridge-knife-draws', action='store_true')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    prior_ref, prior = document(args.prior_plan)
    if args.bridge_knife_draws:
        io.require(prior.get('projection_policy') == POLICY, 'Previous settled-knife plan required for expansion')
    p = ObservableProjection(Path(prior['role_audit']['path']), args.action_trace, args.history_plan,
                             bridge_knife_draws=args.bridge_knife_draws)
    io.require(prior['source'] == p.demo and prior['role_audit'] == p.audit_ref, 'Exact prior emission plan required')
    original = pinned_document(p.audit['original'])
    checkpoints = set(original['checkpoints'])
    io.require(checkpoints == set(prior['source_checkpoints']), 'Source checkpoint set changed')
    p.dependencies.append(prior_ref)
    args.out.mkdir()
    actors = []
    temporary = []
    for old in prior['actors']:
        pawn = old['actor']['pawn']
        raw = args.out/f'temporary-{pawn}.csv'
        rows = p.actor_rows(pawn, raw)
        temporary.append(io.pin(raw))
        next_plan = plan_actor(rows, checkpoints)
        active = {t for span in next_plan['spans'] for t in range(span['first'], span['last']+1)}
        before = {t for span in old['spans'] for t in range(span['first'], span['last']+1)}
        starting_admitted = p.actors[pawn]['history_counts']['forced_grip_history_admitted']
        io.require(before <= active and len(rows) >= old['admitted']
                   and len(rows) == starting_admitted+len(p.recovered[pawn])
                   and sum(p.gaps[pawn].values()) == old['living']-starting_admitted, 'No prior coverage may regress')
        eligible_by_role = Counter(p.recovered[pawn].get(t, 'earlier_cache_entry') for t in active-before)
        actors.append(dict(actor=old['actor'], living=old['living'], admitted=len(rows), **next_plan,
                           original_gap_reasons=p.gaps[pawn], recovered_by_rule=dict(Counter(p.recovered[pawn].values())),
                           additional_eligible_by_rule=dict(eligible_by_role), previously_eligible=old['eligible_labels'],
                           added_draw_labels=sorted(t for t in active-before if p.recovered[pawn].get(t) == DRAW_RULE),
                           first_recovered=min(active-before, default=None)))
        print(pawn, len(rows)-old['admitted'], dict(eligible_by_role), flush=True)
    p.check_unchanged()
    result = dict(schema=prior['schema'], producer=io.pin(__file__), source=p.demo, role_audit=p.audit_ref,
                  projection_policy=BRIDGE_POLICY if args.bridge_knife_draws else POLICY,
                  prior_plan=prior_ref, installed_knife_witness=p.witness,
                  source_checkpoints=sorted(checkpoints), actors=actors, dependencies=p.dependencies,
                  living=prior['living'], admitted=sum(a['admitted'] for a in actors),
                  eligible_labels=sum(a['eligible_labels'] for a in actors), temporary_files=temporary,
                  native_cache_epochs_qualified=False, conversion_qualified=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), admitted=result['admitted'], eligible=result['eligible_labels'])))


if __name__ == '__main__':
    main()

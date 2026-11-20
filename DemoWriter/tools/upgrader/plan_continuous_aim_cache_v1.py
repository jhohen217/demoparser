"""Find history-backed Aim emission spans across every audited source pawn."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .build_continuous_aim_cache_probe_v1 import reads_cached_pose
from .dockcase_output_path_v1 import fresh_directory
from .project_continuous_body_aim_v1 import Projection, io, pinned_document


def plan_actor(rows, checkpoints):
    spans = []
    counts = Counter()
    open_span = None
    previous_label = previous_header = None
    for label, row in sorted(rows.items()):
        header = row['header']
        if (previous_label is None or label != previous_label+1 or label in checkpoints
                or header != previous_header+1):
            open_span = None
            counts['history_boundaries'] += 1
        previous_label, previous_header = label, header
        fields = row['fields']
        if fields['member80.raw8'] == 255 or fields['member94.raw1']:
            role = 'cache_independent'
            if open_span is None:
                open_span = dict(first=label, first_header=header, counts=Counter())
                spans.append(open_span)
        elif reads_cached_pose(row):
            role = 'cache_dependent'
        else:
            role = 'zero_weight_without_hand_flag'
        if open_span is None:
            counts['awaiting_entry_'+role] += 1
        else:
            counts[role] += 1
            open_span['counts'][role] += 1
            open_span.update(last=label, last_header=header)
    eligible = sum(span['last']-span['first']+1 for span in spans)
    io.require(eligible == sum(sum(span['counts'].values()) for span in spans) and
               len(rows) - eligible == sum(n for key, n in counts.items() if key.startswith('awaiting_entry_')),
               'Every admitted source publication must have one planner disposition')
    return dict(eligible_labels=eligible, counts=dict(counts), spans=spans)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('role-audit', 'action-trace', 'history-plan', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    projection = Projection(args.role_audit, args.action_trace, args.history_plan)
    original = pinned_document(projection.audit['original'])
    static_ref = projection.audit['cache_static_audit']
    static = pinned_document(static_ref)
    io.require(static['cached_pose_read_bypassed_at_weight_one_or_hand_flag'] and
               static['cache_entry_update_still_reachable'] and static['high1_lookup_can_allocate']
               and static['client'] == projection.contexts.client
               and all(key.startswith('aim_weight') for key in static['input_counts']),
               'Current cache bypass, entry and standalone-task census required')
    projection.dependencies.append(static_ref)
    checkpoints = set(original['checkpoints'])
    args.out.mkdir()
    actors, temporary = [], []
    for pawn, prior in sorted(projection.actors.items()):
        path = args.out/f'pose-{pawn}.csv'
        rows = projection.actor_rows(pawn, path)
        counts = prior['counts']
        actor_plan = plan_actor(rows, checkpoints)
        actors.append(dict(actor=prior['actor'], living=counts['living'], admitted=len(rows), **actor_plan))
        temporary.append(io.pin(path))
    projection.check_unchanged()
    result = dict(schema='continuous-r22-aim-cache-emission-plan.2000947.v1', producer=io.pin(__file__),
                  source=projection.demo, role_audit=projection.audit_ref,
                  source_checkpoints=sorted(checkpoints), actors=actors, dependencies=projection.dependencies,
                  living=sum(actor['living'] for actor in actors),
                  admitted=sum(actor['admitted'] for actor in actors),
                  eligible_labels=sum(actor['eligible_labels'] for actor in actors),
                  temporary_files=temporary, native_cache_epochs_qualified=False, conversion_qualified=False)
    report = args.out/'result.json'
    with report.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(report), living=result['living'], admitted=result['admitted'],
                          eligible=result['eligible_labels'], spans=sum(len(actor['spans']) for actor in actors))))


if __name__ == '__main__':
    main()

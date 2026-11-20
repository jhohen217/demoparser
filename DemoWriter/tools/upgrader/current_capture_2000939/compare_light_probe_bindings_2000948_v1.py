"""Compare loaded probe inventories from completed numeric captures of the same map."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .. import numeric_evidence_destination_2000947_v1 as io
from ..numeric_report_io_v3 import document
from ..port.prove_light_probe_bindings_2000948_v1 import VOLUMES
from .readonly_scene_owner_2000948_v1 import CLIENT_SHA


def volume_signature(volume):
    # Local entity indices differ across recordings. Multiple volumes may have the same geometry.
    return json.dumps({key: volume[key] for key in ('class_name', 'enabled', 'geometry', 'textures')},
                      sort_keys=True, separators=(',', ':'))


def inventories(path, *, genuine=False):
    reference, report = document(path)
    native_ref, native = document(report['native']['path'])
    io.require(native_ref == report['native'] and report['demo'] == native['demo'], 'Capture lineage changed')
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['modules']['client.dll']['sha256'] == CLIENT_SHA, 'Completed 2000948 capture required')
    if genuine:
        io.require(native['schema'] == 'owned-readonly-genuine-control-playback.2000948.v1',
                   'Genuine recorded reference required')
    io.require(native['owned_process_closed'] and native['alias_removed'] and native['fps_limit_controls_restored']
               and native['process_exit_code'] == report['frames_saved'] == native['frames_saved']
               == native['process_memory_writes'] == native['engine_function_calls'] == 0
               and not native['dll_injection'], 'Clean numeric-only capture required')
    io.require(len(native['samples']) == len(report['samples']) > 0, 'Complete capture samples required')
    for sample, observed in zip(report['samples'], native['samples']):
        tick = observed['actual_paused_console_label']
        io.require(observed['console_label_stable'] and observed['owner_inventory_two_pass_equal']
                   and tick == observed['requested_tick']
                   and sample == dict(tick=tick, **observed['owned_model_inventory']['light_probe_census']),
                   'Exact paired light-probe sample required')
        volumes = sample['volumes']
        io.require({v['class_name'] for v in volumes} == set(VOLUMES) and
                   len({v['index'] for v in volumes}) == len(volumes), 'Complete distinct volume census required')
    return reference, report


def compare(candidate, genuine):
    candidate_ref, left = inventories(candidate)
    genuine_ref, right = inventories(genuine, genuine=True)
    io.require(left['map'] == right['map'], 'Identical map archive required')
    io.require(left['demo']['sha256'] != right['demo']['sha256'], 'Independent genuine recording required')
    samples = []
    for group, capture in [('genuine', right), ('candidate', left)]:
        for sample in capture['samples']:
            volumes = sample['volumes']
            signatures = Counter(map(volume_signature, volumes))
            if not samples:
                baseline = signatures
            statuses = Counter(texture['status'] for volume in volumes for texture in volume['textures'].values())
            samples.append(dict(group=group, tick=sample['tick'], entities_examined=sample['entities_examined'],
                volume_classes=Counter(volume['class_name'] for volume in volumes),
                enabled=sum(volume['enabled'] for volume in volumes), texture_statuses=statuses,
                only_here=[dict(count=count, volume=json.loads(signature))
                           for signature, count in (signatures-baseline).items()],
                only_in_genuine=[dict(count=count, volume=json.loads(signature))
                                 for signature, count in (baseline-signatures).items()]))
    return dict(schema='native-light-probe-binding-comparison.2000948.v1', producer=io.pin(__file__),
                loaded_client_sha256=CLIENT_SHA, map=left['map'],
                candidate=dict(capture=candidate_ref, native=left['native'], demo=left['demo']),
                genuine=dict(capture=genuine_ref, native=right['native'], demo=right['demo']), samples=samples,
                inventories_match=all(not (s['only_here'] or s['only_in_genuine']) for s in samples),
                shader_sampling_measured=False, frames_saved=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('candidate', 'genuine', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    out = args.out.absolute()
    io.ordinary_path(out.parent, (io.ROOT,))
    report = compare(args.candidate.absolute(), args.genuine.absolute())
    with out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(out), inventories_match=report['inventories_match'])))


if __name__ == '__main__':
    main()

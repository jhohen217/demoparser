"""Recompute cached input selection and procedural geometry from retained bytes."""
import argparse
import json
import math
from pathlib import Path
import struct

from .numeric_report_io_v1 import document
from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image
from .current_capture_2000939.readonly_procedural_eye_2000946_v1 import sample_mode, eye_geometry, PROFILE_SHA


from .verify_procedural_eye_geometry_v1 import verify_row


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--audit', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    ar, audit = document(args.audit)
    io.require(audit['schema'] == 'native-procedural-eye-geometry-audit.v1' and audit['rows'], 'Complete procedural audit required')
    nr, native = document(audit['observation']['path'])
    er, epochs = document(audit['recipe_epochs']['path'])
    io.require(nr == audit['observation'] and er == audit['recipe_epochs'] and
               epochs['observation'] == nr and epochs['accepted_frames'] == epochs['unambiguous_resident_identity_frames'],
               'Exact same-observation source recipe parents required')
    raw_rows = [r for w in native['running_windows'] for r in w['rows']]
    io.require(len(raw_rows) == len(audit['rows']) == len(epochs['rows']), 'Complete unfiltered raw parents required')
    for original, row, epoch in zip(raw_rows, audit['rows'], epochs['rows']):
        io.require(row['procedural_input'] == original['graph_fields']['_observed_runtime_tasks']['procedural_eye'] and
                   row['demo_label'] == original['demo_label'] == epoch['demo_label'] and
                   row['client_tick'] == original['client_tick'] == epoch['client_tick'] and
                   epoch['matched_packet_labels'] == [row['packet_label']],
                   'Audited procedural row must equal its original native sample and recipe binding')
    io.require(io.pin(audit['producer']['path']) == audit['producer'], 'Source field auditor changed')
    pr, profile = io.document(Path(audit['rows'][0]['procedural_input']['profile']['path']))
    io.require(pr['sha256'] == PROFILE_SHA and all(r['procedural_input']['profile'] == pr for r in audit['rows']),
               'One exact current native eye getter profile required')
    image = Image(Path(profile['client']['path']), profile['client']['sha256'])
    sentinel = struct.unpack('<f', image.read(profile['globals']['sampler_sentinel'], 4))[0]
    verified = [verify_row(r, profile, sentinel) for r in audit['rows']]
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase verification receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    summary = dict(rows=len(verified), raw_cache_time_matches=sum(r['cache_time_matches'] for r in verified),
                   raw_direct_source_exact=sum(r['direct_source_exact'] for r in verified),
                   geometry_error_max=max(r['geometry_error'] for r in verified),
                   cached_angles_and_geometry_recomputed=True)
    result = dict(schema='procedural-eye-raw-verification.v2', producer=io.pin(__file__), audit=ar,
                  profile=pr, client=profile['client'], summary=summary,
                  raw_observation_rows_match=True, recipe_boundaries_match=True,
                  row_verifier=io.pin(Path(verify_row.__code__.co_filename)),
                  getter_called=False, full_presentation_phase_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()

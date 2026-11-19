"""Store source annotations once while binding every original native row.

The full canonical observation remains mandatory. No native metric or field is
discarded from the reconstructed view, and annotations cannot override it.
"""
import hashlib
import json

from .current_capture_2000938 import destination_dockcase_v1 as io

SCHEMA = 'running-native-component-seam-audit.v3'
ENCODING = 'native-row-sha256-and-source-annotations.v1'


def fingerprint(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode('utf8')).hexdigest().upper()


def project(report, native):
    original = [r for w in native['running_windows'] for r in w['rows']]
    io.require(report['schema'] == 'running-native-component-seam-audit.v2' and
               len(original) == len(report['rows']) == report['accepted_frames'] and original,
               'Complete native/source motion rows required for compact projection')
    rows = []
    for index, (raw, annotated) in enumerate(zip(original, report['rows'])):
        io.require(all(annotated[k] == v for k, v in raw.items()), 'Source annotation changed a native field')
        rows.append(dict(native_row_index=index, native_row_sha256=fingerprint(raw),
                         source_annotations={k: v for k, v in annotated.items() if k not in raw}))
    return dict(report, schema=SCHEMA, row_encoding=ENCODING, native_rows_repeated=False, rows=rows)


def expand(report, native_ref, native):
    io.require(report['observation'] == native_ref, 'Compact source motion parent must match the exact observation')
    if report['schema'] == 'running-native-component-seam-audit.v2':
        return report
    io.require(report['schema'] == SCHEMA and report['row_encoding'] == ENCODING and
               report['native_rows_repeated'] is False, 'Explicit compact source motion encoding required')
    original = [r for w in native['running_windows'] for r in w['rows']]
    io.require(len(original) == len(report['rows']) == report['accepted_frames'] and original,
               'Every original native row must remain in the compact source motion view')
    rows = []
    for index, (raw, annotations) in enumerate(zip(original, report['rows'])):
        values = annotations['source_annotations']
        io.require(annotations['native_row_index'] == index and annotations['native_row_sha256'] == fingerprint(raw) and
                   type(values) is dict and not (values.keys() & raw.keys()),
                   'Exact native row hash/order and non-overriding source annotations required')
        rows.append(dict(raw, **values))
    return dict(report, rows=rows)

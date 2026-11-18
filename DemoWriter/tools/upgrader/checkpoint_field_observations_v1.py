"""Reconcile identical field observations repeated at recorded checkpoints.

The field CLI can emit both a full snapshot and an ordinary packet at the
same label. It supplies no packet ordinal, so conflicting values are refused.
"""
import copy

from .current_capture_2000938 import destination_dockcase_v1 as io


def reconcile(rows, checkpoint_labels):
    unique = []
    seen = {}
    counts = {}
    for row in rows:
        key = (row['tick'], row['entity_id'], row['serial'], row['class_id'],
               tuple(row['field_path']))
        if key not in seen:
            seen[key] = row
            counts[key] = 1
            unique.append(row)
            continue
        io.require(row['tick'] in checkpoint_labels,
                   'Repeated field outside a recorded full checkpoint')
        io.require(row == seen[key],
                   'Conflicting checkpoint field observations require packet ordering')
        counts[key] += 1
    evidence = [dict(field=copy.deepcopy(seen[key]), observations=count)
                for key, count in counts.items() if count > 1]
    return unique, evidence

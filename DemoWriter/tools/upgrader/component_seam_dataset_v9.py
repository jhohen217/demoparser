"""Load actual V4 or V5 provenance; retain one unchanged rate calculation.

The original V4 training reports keep their own complete cold replay. Current
source admission has a separate producer-bound audit path. No report or reader
identity is rewritten to make the two paths agree.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from . import component_seam_dataset_v8 as retained
from . import component_seam_dataset_current_admission_2000947_v1 as current
from .component_seam_dataset_v8 import measured_rows, complete_partitions, direction, AIM_BINS
from .port.prepare_current_source_gate_2000947_v1 import MODULES


def load_audit(path, phase_path):
    _, audit = document(path)
    root = Path(__file__).parent
    if audit['producer'] == io.pin(root/'audit_running_pose_components_v8.py'):
        return retained.load_audit(path, phase_path)
    io.require(audit['producer'] == io.pin(root/'audit_running_pose_components_v9.py'),
               'One explicit original-source audit path required; unknown producer refused')
    return current.load_audit(path, phase_path)


def dependencies():
    root = Path(__file__).parent
    extra = [root/(name+'.py') for name in MODULES.values()]
    extra += [root/name for name in ('component_seam_dataset_v8.py',
        'capture_equivalence_2000947_v2.py', 'port/prepare_current_source_gate_2000947_v1.py',
        'port/prove_source_admission_equivalence_2000947_v1.py',
        'current_capture_2000939/capture_readonly_pose_2000947_v4.py',
        'current_capture_2000939/capture_readonly_pose_2000947_v5.py',
        'current_capture_2000939/validate_recorded_reference_2000946_v2.py',
        'current_capture_2000939/validate_recorded_reference_2000947_v1.py')]
    return retained.dependencies() + [io.pin(path) for path in extra]


def check_dependencies(expected):
    io.require(expected == dependencies(), 'Frozen dual-admission source/phase dependencies changed')

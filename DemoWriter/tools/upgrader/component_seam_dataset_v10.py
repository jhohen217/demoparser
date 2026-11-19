"""Preserve frozen training replay and accept complete current V5 observations."""
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from . import component_seam_dataset_v8 as retained
from . import component_seam_dataset_current_admission_2000947_v2 as current
from .component_seam_dataset_v8 import measured_rows,complete_partitions,direction,AIM_BINS
from .component_seam_dataset_v9 import dependencies as admission_dependencies
from .port.prepare_full_window_audits_2000947_v1 import MODULES


def load_audit(path,phase_path):
    _,audit=document(path);root=Path(__file__).parent
    if audit['producer']==io.pin(root/'audit_running_pose_components_v8.py'):
        return retained.load_audit(path,phase_path)
    io.require(audit['producer']==io.pin(root/'audit_running_pose_components_v10.py'),
               'Exact original-source training or complete current observation auditor required')
    return current.load_audit(path,phase_path)


def dependencies():
    root=Path(__file__).parent
    extra=[root/(name+'.py')for name in MODULES.values()]
    extra+=[root/'component_seam_dataset_v9.py',root/'port/prepare_full_window_audits_2000947_v1.py',
            root/'numeric_evidence_destination_2000947_v1.py']
    return admission_dependencies()+[io.pin(path)for path in extra]


def check_dependencies(expected):
    io.require(expected==dependencies(),'Frozen complete-window source/phase dependencies changed')

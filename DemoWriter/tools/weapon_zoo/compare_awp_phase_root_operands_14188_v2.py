"""V5/V4 schema entry point for the read-only AWP root/phase comparison."""
from pathlib import Path
import hashlib
import importlib.util
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).with_name('compare_awp_phase_root_operands_14188_v1.py')
BASE_SHA256 = 'A721125032FF79A75DA7B4BE35B15F8D28477D2D7C24E5239C105A46B7713A61'
actual = hashlib.sha256(BASE.read_bytes()).hexdigest().upper()
if actual != BASE_SHA256:
    raise ValueError('Frozen comparison core changed')
spec = importlib.util.spec_from_file_location('awp_phase_root_compare_core_v1', BASE)
core = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = core
spec.loader.exec_module(core)
core.EXPECTED_PLAN_SCHEMA = 'owned-awp-phase-root-diagnostic-plan.14188.v5'
core.EXPECTED_RAW_SCHEMA = 'owned-awp-phase-root-scene-operands.14188.v4'


if __name__ == '__main__':
    core.main()

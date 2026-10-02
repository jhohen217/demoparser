"""Narrow fresh-source admission for the closed V4 AWP/SAS diagnostic."""
from __future__ import annotations
import hashlib, importlib.util, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'tools/weapon_zoo/admit_awp_sas_reference_diagnostic_14188_v1.py'
SOURCE_SHA = '1B56E9C85491A75757BA819449DF476AEDF235EBE027F4B69FD3644D3E04D1E9'
PROOF = ROOT / 'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v5/genuine-recording-diagnostic-source-proof.json'
PROOF_SHA = '4F79FBFEADEBF5284BEDEAB0A5694E8C4E91DBA7206BC86557492478C1BB3687'
SCHEDULE = ROOT / 'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v5/awp-sas-recorded-reference-schedule.json'
SCHEDULE_SHA = '372B7908B24457C5DECC41AC22A803598F15C80669520D9C5D1A34415F4ECC9A'

def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def require(value: bool, message: str) -> None:
    if not value:
        raise ValueError(message)

def verify(demo: Path, demo_sha256: str, proof_path: Path, proof_sha256: str,
           schedule_path: Path, schedule_sha256: str) -> dict:
    """Recompute the exact pinned diagnostic bundle and reject substitutions."""
    require(sha(SOURCE) == SOURCE_SHA, 'Source-proof verifier changed')
    require(Path(proof_path).resolve() == PROOF.resolve() and proof_sha256.upper() == PROOF_SHA
            and sha(Path(proof_path)) == PROOF_SHA, 'Recorded source proof path/hash differs')
    require(Path(schedule_path).resolve() == SCHEDULE.resolve() and schedule_sha256.upper() == SCHEDULE_SHA
            and sha(Path(schedule_path)) == SCHEDULE_SHA, 'Recorded schedule path/hash differs')
    spec = importlib.util.spec_from_file_location('awp_sas_source_proof_exact_v4', SOURCE)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    regenerated_proof, _, source_pins = module.verify_reference()
    supplied_proof = json.loads(Path(proof_path).read_text(encoding='utf-8'))
    require(supplied_proof == regenerated_proof, 'Provided proof differs from freshly revalidated source evidence')
    require(demo_sha256.upper() == module.EXPECTED_DEMO_SHA and Path(demo).resolve() == module.DEMO.resolve()
            and sha(Path(demo)) == module.EXPECTED_DEMO_SHA, 'Source recording does not match the verified V4 DEM')
    canonical_schedule = module.build_schedule(Path(proof_path), PROOF_SHA)
    supplied_schedule = json.loads(Path(schedule_path).read_text(encoding='utf-8'))
    require(supplied_schedule == canonical_schedule, 'Provided schedule differs from recomputed V4 source schedule')
    require(supplied_proof['scope']['diagnostic_only'] is True and supplied_proof['scope']['acceptance'] is False
            and supplied_proof['capture_lifecycle']['original_result_status'] == 'failed_or_unqualified',
            'Source bundle is not explicitly diagnostic-only with original run status preserved')
    row = supplied_schedule['samples'][0]
    require(len(supplied_schedule['samples']) == 1 and row['seek'] == row['tick'] == 1300
            and row['steps'] == [] and row['target_index'] == supplied_schedule['observer_control_index'] == 421
            and row['pawn_model'] == 'agents/models/ctm_sas/ctm_sas.vmdl'
            and row['item_definition_index'] == 42 and row['subclass_id'] == 294910436
            and row['weapon_model'] == 'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl'
            and row['inactive_weapon']['item_definition_index'] == 9
            and row['inactive_weapon']['subclass_id'] == 2473296462
            and row['inactive_weapon']['owner_must_match_fresh_pawn_full_handle'] is True,
            'Exact single-tick SAS/active-knife/inactive-AWP schedule differs')
    return {'schema':'awp-sas-source-reference-admission.14188.v1', 'source_proof_path':str(PROOF),
            'source_proof_sha256':PROOF_SHA, 'schedule_path':str(SCHEDULE), 'schedule_sha256':SCHEDULE_SHA,
            'source_pin_count':len(source_pins), 'recorded_source_actor_index':421,
            'recorded_handle_namespace':'SourceTV/DEM only; never copied into runtime identity',
            'diagnostic_only':True, 'acceptance':False, 'pose_or_visibility_accepted':False}

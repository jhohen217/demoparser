"""Owned no-image native diagnostic for the admitted 40,000-write body candidate.

The candidate is admitted only from its real application, complete field-stream,
and structure-preservation receipts. The maintained V20 measurement/cleanup path
is reused with its bounded startup and World8 reader bindings. This does not
inherit native success or physical acceptance from the 198F base.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPORTS = ROOT / 'reports/build-transition-14188-20261001'
V1_PATH = HERE / 'run_named_attachment_with_recovery_manifest_14188_v1.py'
V1_SHA = '2951F00DA7C8F0C71A7475E07F7669CDA53E0C1AAF9CBC6213A96A9F29F9E2C9'
V2_PATH = HERE / 'run_named_attachment_with_recovery_manifest_14188_v2.py'
V2_SHA = 'F804D53C4A86A64FF4554B09EDE82A40679FE07149AD72ECFD53CBF23901CAD1'
V3_PATH = HERE / 'run_named_attachment_with_recovery_manifest_14188_v3.py'
V3_SHA = '87CC8F31D0498DBBCD3B8B7B3F927E2634D00EC452DC50A87B9D7896449CE477'
ROOT_METRIC = REPORTS / 'corrected-wa-native-noimage-v1/audit_named_weapon_root_only_14188_v1.py'
ROOT_METRIC_SHA = '4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639'
V20_PATH = REPORTS / 'corrected-wa-native-noimage-v1/run_named_weapon_attachment_14188_v20.py'
V20_SHA = '9F8649B6643B38548122064CA928F960C17C4C94A54C91F6302FA5887273A503'
STARTUP = HERE / 'awp_owner_body_startup_step_14188_v1.py'
STARTUP_SHA = '10023A2E7972DF49692A7311B0A7CB4DE0FF69473B6AA07A5369AB41E6C950B4'
WORLD = REPORTS / 'corrected-wa-native-noimage-v1/read_owned_world_14188_v8.py'
WORLD_SHA = '0B975F032682FCBBEF03C50E44327703E7C64285B50B1FDC32BB1A61DCCC445F'
TEMPLATE = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/attachment15-awp-root-schedule.json'
TEMPLATE_SHA = '6FB761C1AB55F877439AD9C0798B0ADBEF1CD7FB74D2ABCE155B0D5585B5226A'
ADMITTER = HERE / 'admit_systemic_generated_body_candidate_14188_v1.py'
ADMITTER_SHA = '63FCB0E6D23B985B2DC293FCB46EC99D51A155024ED28A9073647158C99BCDA2'
BASE = ROOT / '.scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem'
BASE_SHA = '8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893'
CANDIDATE = ROOT / '.scratch/systemic-body-state-198f-v1/generated-body-state.dem'
BASE_PROOF = ROOT / '.scratch/final-14188-backward-hud-world-v4-root/validation-receipt.json'
BASE_PROOF_SHA = 'FC0E4497622DED46EE90D84F0E4C8567FFF30EE4C3C75AC0E7D016C752DCD511'
BASE_SCHEDULE = REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/attachment15-awp-root-schedule.json'
BASE_SCHEDULE_SHA = TEMPLATE_SHA
SOURCE_KIND = 'systemic_generated_body_40000_diagnostic'
SCHEDULE_SCHEMA = 'named-weapon-attachment-schedule.14188.v3'
PLAN_SCHEMA = 'named-weapon-attachment-manifest-bound-plan.14188.v1'


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest().upper()


def read(path: Path | str) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load pinned module: ' + str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def frozen_inputs() -> None:
    for path, digest in ((V1_PATH, V1_SHA), (V2_PATH, V2_SHA), (V3_PATH, V3_SHA),
                         (ROOT_METRIC, ROOT_METRIC_SHA), (V20_PATH, V20_SHA),
                         (STARTUP, STARTUP_SHA), (WORLD, WORLD_SHA),
                         (TEMPLATE, TEMPLATE_SHA), (ADMITTER, ADMITTER_SHA),
                         (BASE, BASE_SHA), (BASE_PROOF, BASE_PROOF_SHA)):
        require(path.is_file() and sha(path) == digest, 'Frozen native-gate input changed: ' + str(path))


def modules():
    frozen_inputs()
    v1 = load(V1_PATH, 'systemic_native_manifest_v1')
    v1._systemic_original_prepare = v1.prepare
    v2 = load(V2_PATH, 'systemic_native_startup_v2')
    startup = load(STARTUP, 'systemic_native_startup_v8')
    admission = load(ADMITTER, 'systemic_candidate_admission_v1')
    manifest_v3 = load(V3_PATH, 'systemic_manifest_root_only_v3')
    return v1, v2, startup, admission, manifest_v3


def load_systemic_base(v1, v2, startup, manifest_v3, manifest: Path,
                       manifest_sha: str, runtime: bool):
    # Keep the maintained V3 weapon-root-only capture adapter in the actual
    # V20 module. It preserves strict body validity and only qualifies a
    # uniquely named valid weapon root when other weapon bones are invalid.
    base, verifier, path, pinned, specialized = manifest_v3.load_base('v20')
    _v1, startup_v2 = v2._modules()
    v2._install(base, startup_v2)
    v1.bind(base, verifier, manifest, manifest_sha)
    if runtime:
        base.READER = WORLD
        base.parent.cadence.startup = startup.pause_first_load
    return base, verifier, path, pinned, specialized


def _admission(admission_path: Path, admission_sha: str, candidate: Path,
               application: Path, field_report: Path, structure_report: Path) -> dict:
    require(admission_path.is_file() and sha(admission_path) == admission_sha.upper(),
            'Systemic candidate admission receipt changed')
    require(candidate.is_file(), 'Systemic candidate DEM is absent')
    admitter = load(ADMITTER, 'systemic_candidate_admission_replay')
    rebuilt = admitter.validate_application(candidate, application, field_report, structure_report)
    saved = read(admission_path)
    require(saved == rebuilt, 'Saved systemic admission does not replay from its real receipts')
    require(saved.get('native_execution') is False and saved.get('native_acceptance') is False
            and saved.get('physical_acceptance') is False and saved.get('acceptance') is False,
            'Systemic artifact admission overclaims native or physical success')
    return saved


def expected_schedule(admission_path: Path, admission_sha: str) -> dict:
    require(sha(TEMPLATE) == TEMPLATE_SHA, 'Frozen Attachment15 schedule changed')
    result = copy.deepcopy(read(TEMPLATE))
    result['mapping_proof'] = {'path': str(admission_path.resolve()), 'sha256': admission_sha.upper()}
    require(result.get('schema') == SCHEDULE_SCHEMA and result.get('samples')
            and result['samples'][0].get('tick') == 1549
            and result.get('observer_control_index') == 298,
            'Native measurement scope differs from the frozen 1549 two-repeat schedule')
    return result


def validate_schedule_file(schedule: Path, admission_path: Path, admission_sha: str) -> None:
    require(schedule.is_file() and read(schedule) == expected_schedule(admission_path, admission_sha),
            'Schedule must be the exact Attachment15 1549 geometry contract bound to this admission')


def prepare(base, verifier, v1, v2, startup, manifest_v3, manifest, manifest_sha, out,
            candidate, candidate_sha, schedule, admission_path, admission_sha,
            application, field_report, structure_report):
    require(out.resolve().parent == ROOT / '.scratch' and not out.exists(),
            'Native gate output must be a fresh direct C:.scratch child')
    require(candidate.resolve() == CANDIDATE.resolve()
            and sha(candidate) == candidate_sha.upper(), 'Candidate path/hash differs from systemic V3 output')
    require(sha(manifest) == manifest_sha.upper(), 'Current recovery manifest changed')
    admitted = _admission(admission_path, admission_sha, candidate,
                          application, field_report, structure_report)
    validate_schedule_file(schedule, admission_path, admission_sha)
    # Build a V20-only ancestry plan against its original candidate. Its prior
    # receipt is retained solely as ancestry; all candidate admission below is
    # freshly revalidated from the systemic 40k receipts.
    saved_reader = base.READER
    saved_startup = base.parent.cadence.startup
    base.READER = Path(base.HERE / 'read_owned_world_14188_v7.py')
    base.parent.cadence.startup = v2._modules()[1].pause_first_load
    try:
        # V3.prepare emits its exact root-only helper and specialized-capture
        # hashes while retaining V20 as the ancestry candidate. The gate then
        # rebinds only the systemic candidate and its receipts below.
        original = manifest_v3.prepare(base, verifier, 'v20', manifest, manifest_sha, out,
                                       BASE, BASE_SHA, BASE_SCHEDULE, 'diagnostic',
                                       BASE_PROOF, BASE_PROOF_SHA, 'standard')
    finally:
        base.READER = saved_reader
        base.parent.cadence.startup = saved_startup
    require(original.get('candidate_sha256') == BASE_SHA and original.get('acceptance') is False,
            'V20 ancestry plan is not the pinned 8D278 diagnostic base')
    plan = copy.deepcopy(original)
    plan.update(candidate=str(candidate.resolve()), candidate_sha256=candidate_sha.upper(),
                schedule=str(schedule.resolve()), proof=str(admission_path.resolve()),
                proof_sha256=admission_sha.upper(), source_kind=SOURCE_KIND,
                systemic_candidate_admission=admitted,
                systemic_native_gate={'scope': '1549 two-repeat full body and five weapon-root measurements; 2548 systemic restore is verified by the pinned full-field and structure reports',
                    'measurement_tick': 1549, 'repeats_per_sample': 2,
                    'images_requested': False, 'native_success_inherited': False,
                    'physical_acceptance': False, 'acceptance': False},
                original_v20_ancestry={'candidate': str(BASE.resolve()), 'candidate_sha256': BASE_SHA,
                    'proof': str(BASE_PROOF.resolve()), 'proof_sha256': BASE_PROOF_SHA,
                    'scope': 'V20 runtime lineage only; prior native result is not inherited'},
                native_success_inherited=False, full_noimage_validation_passed=False,
                physical_acceptance=False, acceptance=False,
                systemic_native_adapter_path=str(Path(__file__).resolve()),
                systemic_native_adapter_sha256=sha(__file__),
                systemic_startup_adapter_path=str(STARTUP.resolve()),
                systemic_startup_adapter_sha256=STARTUP_SHA,
                world_reader_path=str(WORLD.resolve()), world_reader_sha256=WORLD_SHA)
    pins = plan.setdefault('pins', {})
    for path in (Path(__file__), ADMITTER, admission_path, application, field_report,
                 structure_report, candidate, schedule, STARTUP, WORLD, BASE, BASE_PROOF,
                 BASE_SCHEDULE, V1_PATH, V2_PATH, V3_PATH, ROOT_METRIC, V20_PATH):
        pins[str(path.resolve())] = sha(path)
    require(pins[str(STARTUP.resolve())] == STARTUP_SHA and pins[str(WORLD.resolve())] == WORLD_SHA,
            'Startup/World8 pins differ')
    return plan


def install_runtime(v1, v2, startup, manifest_v3):
    original_load = v1.load_base
    original_prepare = v1.prepare

    def owned_load(version):
        base, verifier, *rest = manifest_v3.load_base(version)
        require(version == 'v20', 'Only the frozen V20 lifecycle is admitted')
        v2._install(base, v2._modules()[1])
        base.READER = WORLD
        base.parent.cadence.startup = startup.pause_first_load
        return base, verifier, *rest

    def reprepare(base, verifier, version, manifest, manifest_sha, out, candidate,
                  candidate_sha, schedule, kind, admission_path, admission_sha,
                  source_kind=SOURCE_KIND):
        require(source_kind == SOURCE_KIND, 'Systemic source-kind differs')
        plan = ACTIVE_PLAN
        require(plan is not None, 'No reviewed systemic plan is active')
        saved_reader = base.READER
        saved_startup = base.parent.cadence.startup
        base.READER = Path(base.HERE / 'read_owned_world_14188_v7.py')
        base.parent.cadence.startup = v2._modules()[1].pause_first_load
        try:
            return prepare(base, verifier, v1, v2, startup, manifest_v3, manifest, manifest_sha, out,
                           Path(candidate), candidate_sha, Path(schedule),
                           Path(admission_path), admission_sha,
                           Path(plan['systemic_candidate_admission']['application_receipt']['path']),
                           Path(plan['systemic_candidate_admission']['field_preservation']['path']),
                           Path(plan['systemic_candidate_admission']['structure_preservation']['path']))
        finally:
            base.READER = saved_reader
            base.parent.cadence.startup = saved_startup

    v1.load_base = owned_load
    v1.prepare = reprepare
    return original_load, original_prepare


ACTIVE_PLAN = None


def execute(plan_path: Path, plan_sha: str, manifest: Path, manifest_sha: str,
            candidate: Path, application: Path, field_report: Path,
            structure_report: Path, admission_path: Path, admission_sha: str,
            schedule: Path) -> None:
    global ACTIVE_PLAN
    v1, v2, startup, _, manifest_v3 = modules()
    require(sha(plan_path) == plan_sha.upper(), 'Reviewed systemic native plan changed')
    plan = read(plan_path)
    require(plan.get('schema') == PLAN_SCHEMA and plan.get('source_kind') == SOURCE_KIND
            and plan.get('systemic_native_adapter_sha256') == sha(__file__)
            and plan.get('native_success_inherited') is False
            and plan.get('physical_acceptance') is False and plan.get('acceptance') is False,
            'Systemic native plan scope or source pin differs')
    require(Path(plan.get('recovery_manifest_path', '')).resolve() == manifest.resolve()
            and plan.get('recovery_manifest_sha256') == manifest_sha.upper(),
            'Execution recovery manifest differs from reviewed plan')
    require(Path(plan.get('candidate', '')).resolve() == candidate.resolve()
            and Path(plan.get('schedule', '')).resolve() == schedule.resolve()
            and Path(plan.get('proof', '')).resolve() == admission_path.resolve()
            and plan.get('proof_sha256') == admission_sha.upper(),
            'Execution candidate/admission/schedule arguments differ from reviewed plan')
    saved_admission = plan.get('systemic_candidate_admission', {})
    require(Path(saved_admission.get('application_receipt', {}).get('path', '')).resolve() == application.resolve()
            and Path(saved_admission.get('field_preservation', {}).get('path', '')).resolve() == field_report.resolve()
            and Path(saved_admission.get('structure_preservation', {}).get('path', '')).resolve() == structure_report.resolve(),
            'Execution application/preservation receipt paths differ from reviewed admission')
    require(_admission(admission_path, admission_sha, candidate, application,
                       field_report, structure_report) == saved_admission,
            'Execution systemic artifact admission no longer reproduces')
    validate_schedule_file(schedule, admission_path, admission_sha)
    require(plan.get('pins') and all(sha(p) == h for p, h in plan['pins'].items()),
            'A systemic native plan input changed')
    load_systemic_base(v1, v2, startup, manifest_v3, manifest, manifest_sha, runtime=False)
    old_load, old_prepare = install_runtime(v1, v2, startup, manifest_v3)
    ACTIVE_PLAN = plan
    try:
        # V1.execute recomputes its plan before its first external action. The
        # installed loader/reprepare hooks preserve that production boundary.
        v1.execute(plan_path, plan_sha.upper(), manifest, manifest_sha.upper())
    finally:
        v1.load_base, v1.prepare = old_load, old_prepare
        ACTIVE_PLAN = None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--recovery-manifest', type=Path, required=True)
    ap.add_argument('--recovery-manifest-sha256', required=True)
    ap.add_argument('--candidate', type=Path, required=True)
    ap.add_argument('--application', type=Path, required=True)
    ap.add_argument('--field-report', type=Path, required=True)
    ap.add_argument('--structure-report', type=Path, required=True)
    ap.add_argument('--admission', type=Path, required=True)
    ap.add_argument('--admission-sha256', required=True)
    ap.add_argument('--schedule', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--plan-sha256')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()
    if a.execute:
        require(a.plan_sha256 is not None, 'Reviewed plan SHA required')
        execute(a.plan, a.plan_sha256, a.recovery_manifest, a.recovery_manifest_sha256,
                a.candidate, a.application, a.field_report, a.structure_report,
                a.admission, a.admission_sha256, a.schedule)
        return
    v1, v2, startup, _, manifest_v3 = modules()
    require(not a.plan.exists() and not a.schedule.exists(), 'Refusing to overwrite plan or schedule')
    require(a.out is not None, 'Fresh output path required')
    schedule_obj = expected_schedule(a.admission, a.admission_sha256)
    _admission(a.admission, a.admission_sha256, a.candidate,
               a.application, a.field_report, a.structure_report)
    a.schedule.parent.mkdir(parents=True, exist_ok=True)
    with a.schedule.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(schedule_obj, indent=2, allow_nan=False) + '\n')
    base, verifier, *_ = load_systemic_base(v1, v2, startup, manifest_v3,
                                            a.recovery_manifest, a.recovery_manifest_sha256, runtime=False)
    p = prepare(base, verifier, v1, v2, startup, manifest_v3, a.recovery_manifest,
                a.recovery_manifest_sha256, a.out, a.candidate, sha(a.candidate),
                a.schedule, a.admission, a.admission_sha256,
                a.application, a.field_report, a.structure_report)
    with a.plan.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(p, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'plan': str(a.plan.resolve()), 'plan_sha256': sha(a.plan),
                      'schedule': str(a.schedule.resolve()), 'schedule_sha256': sha(a.schedule),
                      'native_execution': False, 'physical_acceptance': False, 'acceptance': False}))


if __name__ == '__main__':
    main()

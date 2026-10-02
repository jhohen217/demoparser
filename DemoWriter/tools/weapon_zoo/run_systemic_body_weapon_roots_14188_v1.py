"""Owned no-image post-render five-weapon-root diagnostic for admitted 6B.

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
import inspect
import json
import sys
import textwrap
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
GATE_RECEIPT = ROOT / '.scratch/systemic-body-native-gate-v1/attachment-validation-receipt.json'
GATE_WORLD = ROOT / '.scratch/systemic-body-native-gate-v1/Awp326Direct1549-admission.json'
REFERENCE_RECEIPT = ROOT / '.scratch/matched-wb326-reference-current76277-root-v2/attachment-validation-receipt.json'
REFERENCE_CLOSURE = ROOT / '.scratch/matched-wb326-reference-current76277-root-v2/closure-addendum-v1.json'


def verify_sixb_boundary(gate_path: Path = GATE_RECEIPT, world_path: Path = GATE_WORLD) -> dict:
    """Admit only the real closed 6B world/owner row, retaining its callback failure."""
    gate = read(gate_path); world = read(world_path)
    require(gate.get('schema') == 'named-weapon-attachment-run.14188.v20'
            and gate.get('kind') == 'diagnostic' and gate.get('candidate_sha256') == '6B61DAD8D2337336FF632B541A90F12114E81D4F2D0D0755863EB7A086FDC03B'
            and gate.get('closed') is True and gate.get('owned_exit_code') == 0
            and gate.get('post_host_clear') is True and gate.get('acceptance') is False
            and not gate.get('measurements') and isinstance(gate.get('failure'), dict),
            'Existing 6B gate must remain an explicitly failed, closed identity-only run')
    require(all(sha(p) == h for p, h in gate['pins'].items()), '6B gate historical input pin changed')
    require(world.get('schema') == 'owned-world-HUD-engine-pause-census.14188.v7'
            and world.get('diagnostic_only') is True and world.get('no_native_calls_or_writes') is True
            and world.get('acceptance') is False and world.get('comparison', {}).get('verified') is True,
            '6B boundary world read is not a verified diagnostic')
    owner, process = gate.get('owner', {}), world.get('process', {})
    require(process.get('pid') == owner.get('cs2_pid')
            and process.get('created_utc_ticks') == owner.get('expected_process_start_utc_ticks')
            and process.get('owner_token') == owner.get('owner_token')
            and owner.get('owner_token_verified') is True,
            '6B boundary world owner differs from closed gate owner')
    require(world.get('observer_target_is_census_target') is True
            and world.get('observer_camera', {}).get('local_current_pawn', {}).get('observer', {}).get('mode_u8') == 3,
            '6B target is not the exact selected chase pawn')
    pawns = [x for x in world.get('after', {}).get('player_pawns', [])
             if x.get('pawn', {}).get('index') == 326]
    require(len(pawns) == 1 and pawns[0]['pawn']['handle'] == 22577478
            and pawns[0]['presentation']['scene_model_name'] == 'agents/models/ctm_sas/ctm_sas.vmdl',
            '6B boundary actor full handle/model differs')
    target = world.get('target', {})
    require(target.get('pawn_full_handle') == 22577478 and target.get('HUD_match_measured') is True,
            '6B target HUD/full pawn handle differs')
    active = target.get('active', {})
    require(active.get('identity', {}).get('handle') == 11961235
            and active.get('econ_identity', {}).get('item_definition_index') == 42
            and active.get('presentation', {}).get('owner', {}).get('handle') == 22577478,
            '6B active knife full-handle/owner/econ differs')
    carried = [active, *target.get('inactive_same_owner', [])]
    require(len(carried) == 5 and len({x.get('identity', {}).get('handle') for x in carried}) == 5,
            '6B boundary did not prove exactly five carried weapons')
    for weapon in carried:
        require(weapon.get('presentation', {}).get('owner', {}).get('handle') == 22577478
                and weapon.get('presentation', {}).get('scene_owner') == weapon.get('identity', {}).get('entity'),
                '6B weapon full owner or scene backlink differs')
    awps = [x for x in carried if x.get('econ_identity', {}).get('item_definition_index') == 9]
    require(len(awps) == 1 and awps[0].get('identity', {}).get('rtti', {}).get('name') == '.?AVC_WeaponAWP@@'
            and awps[0].get('identity', {}).get('handle') == 15827518
            and awps[0].get('presentation', {}).get('scene_model_name') == EXPECTED_MODELS[9],
            '6B stowed AWP identity/model is not the exact expected entity')
    return {'gate_receipt': {'path': str(gate_path.resolve()), 'sha256': sha(gate_path),
                             'failure_retained': gate['failure'], 'closed': True,
                             'measurement_complete': False, 'acceptance': False},
            'world_boundary': {'path': str(world_path.resolve()), 'sha256': sha(world_path),
                               'public_tick': 1549, 'pawn_handle': 22577478,
                               'controller_handle': 11665420, 'recorded_name': 'Srb-011',
                               'model': 'agents/models/ctm_sas/ctm_sas.vmdl',
                               'carried_full_handles': [x['identity']['handle'] for x in carried],
                               'stowed_awp_full_handle': awps[0]['identity']['handle'],
                               'pose_capture_not_proven': True},
            'acceptance': False}


def verify_reference_baseline() -> dict:
    receipt = read(REFERENCE_RECEIPT); closure = read(REFERENCE_CLOSURE)
    receipt_sha = sha(REFERENCE_RECEIPT)
    require(receipt.get('schema') == 'named-weapon-attachment-run.14188.v19'
            and receipt.get('kind') == 'diagnostic' and receipt.get('measurement_complete') is True
            and receipt.get('closed') is False and receipt.get('strict_pose_phase_qualified') is True
            and len(receipt.get('measurements', [])) == 2,
            'Reference measurements do not match the retained two-repeat diagnostic')
    require(all(sha(p) == h for p, h in receipt['pins'].items()), 'Reference receipt source pin changed')
    require(closure.get('schema') == 'attachment-owned-closure-addendum.v1'
            and closure.get('original_receipt_sha256') == receipt_sha
            and closure.get('original_closed') is False and closure.get('recovered_closed') is True
            and closure.get('original_owned_exit_code') == 0 and closure.get('configuration_restored') is True,
            'Separate reference closure addendum does not bind the original receipt')
    census_path = Path(closure['post_host_census_path'])
    require(sha(REFERENCE_CLOSURE) == hashlib.sha256(REFERENCE_CLOSURE.read_bytes()).hexdigest().upper()
            and sha(census_path) == closure['post_host_census_sha256'], 'Reference closure census pin changed')
    census = read(census_path)
    require(census.get('occupancy_and_known_baselines_clear') is True
            and census.get('apps') == [] and census.get('ports') == [],
            'Reference recovered host census is not clear')
    for measurement in receipt['measurements']:
        require(measurement.get('public_tick') == 6988 and measurement.get('target_index') == 165
                and measurement.get('repeat') in (0, 1) and measurement.get('whole_weapon_skeleton_qualified') is False
                and len(measurement.get('weapons', [])) == 5,
                'Reference group is outside the exact same-phase five-root scope')
        items = {w.get('econ_identity', {}).get('item_definition_index') for w in measurement['weapons']}
        require(items == EXPECTED_ITEMS, 'Reference carried items differ from the 6B control set')
        require(all(len(w.get('root_world_3x4', [])) == 12 and w.get('named_root') == 'weapon'
                    for w in measurement['weapons']), 'Reference absolute weapon-root matrices missing')
        require(any(w.get('econ_identity', {}).get('item_definition_index') == 9 and not w.get('active')
                    for w in measurement['weapons']), 'Reference inactive AWP root row missing')
    return {'receipt': {'path': str(REFERENCE_RECEIPT.resolve()), 'sha256': receipt_sha,
                        'pins_verified': len(receipt['pins']), 'measurement_count': 2,
                        'source_kind': 'closed-genuine-recording-diagnostic'},
            'closure_addendum': {'path': str(REFERENCE_CLOSURE.resolve()), 'sha256': sha(REFERENCE_CLOSURE),
                                 'recovered_closed': True, 'post_host_census_sha256': closure['post_host_census_sha256'],
                                 'original_receipt_preserved': True},
            'scope': 'Reused root-only post-render reference measurements; original closure=false retained and linked to separate recovery addendum.',
            'acceptance': False}
# v2 auditor: compares callbacks to ONE native tick (v1 compared native vs public tick and could never pass a group).
ROOTS_ONLY = HERE / 'audit_named_weapon_roots_only_14188_v2.py'
ROOTS_ONLY_SHA = '416E8526DF959917D1109E5063F967D1F2BC1E70CB2D91D8E41EBD527EC5DFD0'


def _roots_only_constants():
    spec = importlib.util.spec_from_file_location('systemic_roots_only_constants', ROOTS_ONLY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return frozenset(mod.EXPECTED_ITEMS), dict(mod.EXPECTED_MODELS)


EXPECTED_ITEMS, EXPECTED_MODELS = _roots_only_constants()
PHASE_READER = ROOT / 'tools/weapon_zoo/read_owned_awp_phase_operands_14188_v5.py'
PHASE_READER_SHA = 'F06D1976B4A591EC152891031841335C03BBA270BE7B5141FB6868E3BD856273'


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
    require(ROOTS_ONLY.is_file() and sha(ROOTS_ONLY) == ROOTS_ONLY_SHA,
            'Weapons-only root auditor changed')
    require(PHASE_READER.is_file() and sha(PHASE_READER) == PHASE_READER_SHA,
            'Pinned AWP phase reader changed')


def modules():
    frozen_inputs()
    v1 = load(V1_PATH, 'systemic_native_manifest_v1')
    v1._systemic_original_prepare = v1.prepare
    v2 = load(V2_PATH, 'systemic_native_startup_v2')
    startup = load(STARTUP, 'systemic_native_startup_v8')
    admission = load(ADMITTER, 'systemic_candidate_admission_v1')
    manifest_v3 = load(V3_PATH, 'systemic_manifest_root_only_v3')
    return v1, v2, startup, admission, manifest_v3


def specialize_execute_for_roots(base) -> str:
    """Replace only body snapshot/audit calls with five root-only outputs."""
    source = textwrap.dedent(inspect.getsource(base.execute))
    # inspect.getsource reads the original V20 file, not V3's specialized text,
    # so V3's plan-driven NVIDIA event guard must be re-applied here as well.
    old_event = "state['latest_all_nvidia_provider_event']['record_id']==76139"
    new_event = "state['latest_all_nvidia_provider_event']['record_id']==plan['recovery_context_admission']['expected_nvidia_event_record_id']"
    require(source.count(old_event) == 1, 'Frozen V20 event guard differs')
    source = source.replace(old_event, new_event)
    old_capture = "require(measured['all_bones_valid'],'Incomplete exact-target pose');return measured"
    new_capture = ("if measured.get('all_bones_valid') is not True:\n"
                   "            root_only_capture.qualify_capture(measured,row,manifest)\n"
                   "        return measured")
    require(source.count(old_capture) == 1, 'Frozen V20 capture validity callsite differs')
    source = source.replace(old_capture, new_capture)
    old_group = """body0=capture(tag+'-body-before',sample['tick'],actor,clock);wp=[]
                    for i,w in enumerate(weapons):wp.append({'pose':capture(tag+'-weapon-'+str(i),sample['tick'],w,clock),'model':w['presentation']['scene_model_name'],'identity':w['identity'],'econ_identity':w['econ_identity']})
                    body1=capture(tag+'-body-after',sample['tick'],actor,clock);after=read(tag+'-after',sample);group_context=exact_bracket(before,after)
                    result=bone_metric.audit_group(body0,body1,sample['pawn_model'],wp,before['target']['active']['identity']['handle'],manifest);result.update(engine_pause_matrix_group=group_context,label=label,geometry_key=sample['geometry_key'],public_tick=sample['tick'],target_index=sample['target_index'],repeat=repeat,body_render_object_observations=after['render_object_observations'],raw_component_observations=after['raw_components'],holster_cache_observations=after['holster_cache_observations'])"""
    new_group = """wp=[]
                    for i,w in enumerate(weapons):wp.append({'pose':capture(tag+'-weapon-'+str(i),sample['tick'],w,clock),'model':w['presentation']['scene_model_name'],'identity':w['identity'],'econ_identity':w['econ_identity']})
                    after=read(tag+'-after',sample);group_context=exact_bracket(before,after)
                    result=weapon_roots_metric.audit_group(wp,before['target']['active']['identity']['handle'],sample,manifest);result.update(engine_pause_matrix_group=group_context,label=label,geometry_key=sample['geometry_key'],public_tick=sample['tick'],target_index=sample['target_index'],repeat=repeat,body_render_object_observations=after['render_object_observations'],raw_component_observations=after['raw_components'],holster_cache_observations=after['holster_cache_observations'])"""
    require(source.count(old_group) == 1, 'Frozen V20 body/weapon group callsite differs')
    source = source.replace(old_group, new_group)
    old_phase_call = "tag=label+'-r'+str(repeat);before=read(tag+'-before',sample);actor,weapons=sample_actor(before,sample);clock=before['raw_clock_bracket'][0]"
    new_phase_call = """tag=label+'-r'+str(repeat);before=read(tag+'-before',sample);actor,weapons=sample_actor(before,sample)
                    awps=[w for w in weapons if w['econ_identity']['item_definition_index']==9]
                    require(len(awps)==1 and awps[0]['identity']['rtti']['name']=='.?AVC_WeaponAWP@@','Exact owned AWP for phase read absent')
                    phase_path=out/(tag+'-awp-phase-v5.json');phase_result=None;phase_error=None
                    phase_before=simple.exact_tick(nc,sample['tick'])
                    try:
                        phase_args=argparse.Namespace(pid=sess.data['cs2_pid'],expected_process_start_utc_ticks=sess.data['expected_process_start_utc_ticks'],owner_token=sess.data['owner_token'],target_index=awps[0]['identity']['handle']&0x7fff,binding_receipt=out/(tag+'-before.json'),binding_receipt_sha256=sha(out/(tag+'-before.json')),output=phase_path)
                        phase_result=awp_phase_reader.capture(phase_args)
                    except Exception as phase_exc:
                        phase_error={'type':type(phase_exc).__name__,'message':str(phase_exc),'measurement_unadmitted':True,'acceptance':False}
                    phase_after=simple.exact_tick(nc,sample['tick'])
                    require(phase_before==phase_after,'Public cursor changed across optional AWP phase read')
                    if phase_result is not None:
                        write(phase_path,phase_result)
                        receipt.setdefault('awp_phase_samples',[]).append({'label':tag,'status':'read','path':str(phase_path),'sha256':sha(phase_path),'tick_before':phase_before,'tick_after':phase_after,'acceptance':False})
                    else:
                        failure_sidecar=Path(str(phase_path)+'.failure.json')
                        receipt.setdefault('awp_phase_samples',[]).append({'label':tag,'status':'unavailable-diagnostic','error':phase_error,'failure_sidecar':str(failure_sidecar) if failure_sidecar.exists() else None,'failure_sidecar_sha256':sha(failure_sidecar) if failure_sidecar.exists() else None,'tick_before':phase_before,'tick_after':phase_after,'acceptance':False})
                    clock=before['raw_clock_bracket'][0]"""
    require(source.count(old_phase_call) == 1, 'Frozen V20 repeat-entry point differs')
    source = source.replace(old_phase_call, new_phase_call)
    namespace = base.__dict__
    exec(compile(source, str(V20_PATH), 'exec'), namespace)
    base.execute = namespace['execute']
    base.weapon_roots_metric = load(ROOTS_ONLY, 'systemic_weapon_roots_only_v1')
    base.awp_phase_reader = load(PHASE_READER, 'systemic_awp_phase_reader_v5')
    base.__dict__['awp_phase_reader'] = base.awp_phase_reader
    base.roots_only_execute_sha256 = hashlib.sha256(source.encode('utf-8')).hexdigest().upper()
    require("'-body-before'" not in source and "'-body-after'" not in source,
            'Weapons-only source still requests body callbacks')
    require('76139' not in source and new_event in source,
            'Weapons-only source lost the plan-driven event guard')
    return base.roots_only_execute_sha256


def load_systemic_base(v1, v2, startup, manifest_v3, manifest: Path,
                       manifest_sha: str, runtime: bool):
    # Keep the maintained V3 weapon-root-only capture adapter in the actual
    # V20 module. It preserves strict body validity and only qualifies a
    # uniquely named valid weapon root when other weapon bones are invalid.
    base, verifier, path, pinned, specialized = manifest_v3.load_base('v20')
    _v1, startup_v2 = v2._modules()
    v2._install(base, startup_v2)
    v1.bind(base, verifier, manifest, manifest_sha)
    root_source_sha = specialize_execute_for_roots(base)
    base.systemic_weapon_roots_only_source_sha256 = root_source_sha
    if runtime:
        base.READER = WORLD
        base.parent.cadence.startup = startup.pause_first_load
    return base, verifier, path, pinned, specialized, root_source_sha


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


PATH_VARIANT = 'direct'


def expected_schedule(admission_path: Path, admission_sha: str) -> dict:
    require(sha(TEMPLATE) == TEMPLATE_SHA, 'Frozen Attachment15 schedule changed')
    result = copy.deepcopy(read(TEMPLATE))
    result['mapping_proof'] = {'path': str(admission_path.resolve()), 'sha256': admission_sha.upper()}
    if PATH_VARIANT == 'both':
        # Same file, same tick 1549, two approach paths: the frozen direct seek, then seek 1547 + one ordinary step.
        ordinary = copy.deepcopy(result['samples'][0])
        ordinary.update(label='Awp326Ordinary1549', seek=1547, steps=[1549])
        result['samples'].append(ordinary)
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
    # Truthful bridge: the real closed 6B gate (failure retained) and the real
    # post-render reference with its separate recovery addendum.
    sixb_boundary = verify_sixb_boundary()
    reference_baseline = verify_reference_baseline()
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
                sixb_boundary=sixb_boundary, reference_baseline=reference_baseline,
                systemic_native_gate={'scope': '1549 two-repeat five absolute named weapon-root matrices only; no body callback is requested. 2548 systemic restore is separately pinned by full-field and structure reports.',
                    'measurement_tick': 1549, 'repeats_per_sample': 2, 'weapon_root_count': 5,
                    'body_callback_requested': False, 'whole_body_qualified': False,
                    'images_requested': False, 'native_success_inherited': False,
                    'physical_acceptance': False, 'acceptance': False},
                original_v20_ancestry={'candidate': str(BASE.resolve()), 'candidate_sha256': BASE_SHA,
                    'proof': str(BASE_PROOF.resolve()), 'proof_sha256': BASE_PROOF_SHA,
                    'scope': 'V20 runtime lineage only; prior native result is not inherited'},
                weapon_roots_only={'path':str(ROOTS_ONLY.resolve()),'sha256':ROOTS_ONLY_SHA,
                    'specialized_execute_sha256':base.systemic_weapon_roots_only_source_sha256,
                    'scope':'skip body capture requests and body audit; retain V20 exact owned selector, paused clocks, snapshot cutoff, weapon identities and root-valid/model-order requirements'},
                awp_phase_read={'reader_path':str(PHASE_READER.resolve()),'reader_sha256':PHASE_READER_SHA,
                    'scope':'optional same-owned-session raw AWP/controller/body operands per repeat; separately reported and never a root/body acceptance substitute'},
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
                 BASE_SCHEDULE, V1_PATH, V2_PATH, V3_PATH, ROOT_METRIC, V20_PATH, ROOTS_ONLY, PHASE_READER,
                 GATE_RECEIPT, GATE_WORLD, REFERENCE_RECEIPT, REFERENCE_CLOSURE):
        pins[str(path.resolve())] = sha(path)
    pins[str(ROOTS_ONLY.resolve())] = ROOTS_ONLY_SHA
    require(pins[str(STARTUP.resolve())] == STARTUP_SHA and pins[str(WORLD.resolve())] == WORLD_SHA,
            'Startup/World8 pins differ')
    if PATH_VARIANT == 'both':
        plan['routine_timeout_seconds'] = 2700  # two samples x two repeats, each with its own seek and selector
        # The plan inherits V20's ancestry samples (one direct 1549 sample); bind the admitted two-path schedule instead.
        plan['samples'] = copy.deepcopy(read(schedule)['samples'])
    return plan


def install_runtime(v1, v2, startup, manifest_v3, check_only=False):
    original_load = v1.load_base
    original_prepare = v1.prepare

    def owned_load(version):
        base, verifier, *rest = manifest_v3.load_base(version)
        require(version == 'v20', 'Only the frozen V20 lifecycle is admitted')
        v2._install(base, v2._modules()[1])
        base.READER = WORLD
        base.parent.cadence.startup = startup.pause_first_load
        base.systemic_weapon_roots_only_source_sha256 = specialize_execute_for_roots(base)
        if check_only:
            def preamble_only(path, pin):
                # Exactly V20 execute's first two statements; stops before out.mkdir or any launch.
                require(sha(path) == pin.upper(), 'Explicit plan hash differs')
                saved = json.loads(Path(path).read_text())
                regenerated = base.prepare(Path(saved['output']), Path(saved['candidate']), saved['candidate_sha256'],
                                           Path(saved['schedule']), saved['kind'], Path(saved['proof']),
                                           saved['proof_sha256'], saved.get('source_kind', 'standard'))
                differing = sorted(k for k in set(saved) | set(regenerated) if saved.get(k) != regenerated.get(k))
                require(not differing, 'Reviewed plan/input changed: ' + ', '.join(differing))
                return {'check_only': True, 'plan_regenerates_exactly': True, 'native_execution': False}
            base.execute = preamble_only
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
            schedule: Path, check_only: bool = False):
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
    old_load, old_prepare = install_runtime(v1, v2, startup, manifest_v3, check_only)
    ACTIVE_PLAN = plan
    try:
        # V1.execute recomputes its plan before its first external action. The
        # installed loader/reprepare hooks preserve that production boundary.
        return v1.execute(plan_path, plan_sha.upper(), manifest, manifest_sha.upper())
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
    ap.add_argument('--path-variant', choices=('direct', 'both'), default='direct',
                    help="'both' adds a second 1549 sample reached by seek 1547 + one ordinary step (H1 path-dependence test)")
    ap.add_argument('--check-only', action='store_true',
                    help='with --execute: run every pre-launch check and the plan regeneration, then stop')
    a = ap.parse_args()
    global PATH_VARIANT
    PATH_VARIANT = a.path_variant
    if a.execute:
        require(a.plan_sha256 is not None, 'Reviewed plan SHA required')
        result = execute(a.plan, a.plan_sha256, a.recovery_manifest, a.recovery_manifest_sha256,
                         a.candidate, a.application, a.field_report, a.structure_report,
                         a.admission, a.admission_sha256, a.schedule, a.check_only)
        if a.check_only:
            print(json.dumps(result))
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

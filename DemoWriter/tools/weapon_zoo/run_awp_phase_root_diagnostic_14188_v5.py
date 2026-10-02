"""Additive matched read-only phase/root diagnostic using the frozen V3 lifecycle.

No demo writes, injection, capture frames or engine calls. Both cases are fresh;
the old V2 reference words remain historical evidence, not new operand samples.
"""
from pathlib import Path
import argparse, contextlib, copy, hashlib, importlib.util, json, sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPORTS = ROOT / 'reports/build-transition-14188-20261001'
BASE = HERE / 'run_controller_words_diagnostic_14188_v3.py'
BASE_SHA = '05DEA70BCB049633E8F0C9273F1532ECB78700DB3078F3E981D833963CEB781F'
READER = HERE / 'read_owned_awp_phase_operands_14188_v4.py'
READER_SHA = 'CC4CB96B97DCFD000A1CC2F43218B505ECD63E99EDBA0BB79AA3EBCDE2730898'
APPLICATION = ROOT / '.scratch/awp-animtime-native-premise-schedule-v2/application-transcript.json'
APPLICATION_SHA = '0B9AD19AEEA499AA17DD4ADA668C779E9A21FBE5A9CFC528CB07F11EBCDCD4CF'
AUDIT = ROOT / '.scratch/awp-animtime-preservation-audit-v2/audit-v2.json'
AUDIT_SHA = '3D85AA299BE3B39BCBC9A200F82ADEE012D3B4944FDF87AE17E0D3AC43BFE780'
TARGET = ROOT / '.scratch/awp-animtime-native-premise-schedule-v2/awp-animtime-diagnostic.dem'
TARGET_SHA = 'B3376CFAF57282C53BA0C6859B8EAD751AC23C8A4E137D9B6BAFBF0A55DD38D4'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

require(sha(BASE) == BASE_SHA, 'Frozen lifecycle V3 changed')
spec = importlib.util.spec_from_file_location('awp_phase_root_frozen_lifecycle', BASE)
base = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = base
spec.loader.exec_module(base)
ORIGINAL_PLAN = base.make_plan
ORIGINAL_ADMISSION = base.admit_word_result

def extra_pins():
    require(len(READER_SHA) == 64 and sha(READER) == READER_SHA,
            'Phase/root reader is not frozen')
    require(sha(APPLICATION) == APPLICATION_SHA and sha(AUDIT) == AUDIT_SHA,
            'B337 derivation/preservation changed')
    require(sha(TARGET) == TARGET_SHA, 'B337 diagnostic DEM changed')
    app = json.loads(APPLICATION.read_text(encoding='utf-8'))
    audit = json.loads(AUDIT.read_text(encoding='utf-8'))
    require(app['output_demo']['sha256'] == TARGET_SHA
            and app['actual_execution']['writer_exit_code'] == 0
            and app['accepted'] is False and app['promoted'] is False,
            'B337 actual application/scope differs')
    require(audit['candidate']['sha256'] == TARGET_SHA
            and audit['full_field_export']['all_other_field_rows_identical_in_order'] is True
            and audit['entity_lifecycles']['equal'] is True
            and audit['native_acceptance'] is False,
            'B337 preservation/scope differs')
    reader_spec = importlib.util.spec_from_file_location('awp_phase_root_reader_static', READER)
    reader = importlib.util.module_from_spec(reader_spec)
    sys.modules[reader_spec.name] = reader
    reader_spec.loader.exec_module(reader)
    reader_pins = reader.verify()
    reader.v2.verify_static()
    _, ancestor_pins = reader.v2.v1.verify()
    reader_pins.update(ancestor_pins)
    reader_pins[str(reader.v2.STATIC_PROOF.resolve())] = reader.v2.STATIC_PROOF_SHA
    return reader_pins | {str(p.resolve()): h for p, h in (
        (BASE, BASE_SHA), (READER, READER_SHA),
        (APPLICATION, APPLICATION_SHA), (AUDIT, AUDIT_SHA), (TARGET, TARGET_SHA),
        (Path(__file__), sha(__file__)),
    )}

def make_plan(path, output):
    pins = extra_pins()
    plan = ORIGINAL_PLAN(path, output)
    plan['schema'] = 'owned-awp-phase-root-diagnostic-plan.14188.v5'
    plan['inputs'].update(pins)
    plan['historical_v2_evidence'] = plan.pop('reused_v2_evidence')
    plan['historical_v2_evidence']['scope'] = (
        'Retained closed prior reference/failed target ancestry only; '
        'both current phase/root cases are measured fresh.'
    )
    plan['capture_contract'].update({
        'reader': str(READER.resolve()), 'raw_words_reader_sha256': READER_SHA,
        'fresh_reference_and_target': True,
        'phase_operands': 'model scale/C8 and qualified provider cached offsets/dirty flag',
        'root_scene_operands': 'exact current AWP root0 and scene raw32B, count7/root bit0',
        'callback_output_pointer_read': False,
        'evaluated_cycle': False, 'phase_equivalence': False,
    })
    plan['reference_provenance']['b337_application_sha256'] = APPLICATION_SHA
    plan['reference_provenance']['b337_full_preservation_sha256'] = AUDIT_SHA
    return plan

def admit_result(raw):
    # The frozen ancestor still admits its historical V1 reference. Fresh cases
    # use the new exact schema and retain the original sampler inside each side.
    if raw.get('schema') == 'owned-native-animation-controller-raw-words.14188.v1':
        return ORIGINAL_ADMISSION(raw)
    require(raw.get('schema') == 'owned-awp-phase-root-scene-operands.14188.v4'
            and raw.get('acceptance') is False and raw.get('physical_acceptance') is False
            and raw.get('native_function_calls') == 0
            and raw.get('process_memory_writes') == 0 and raw.get('images') == 0,
            'Fresh phase/root reader scope/schema differs')
    obs = raw['observation']
    require(obs.get('sampled_state_equal') is True
            and len(obs.get('observations', [])) == 3 and obs['before'] == obs['after'],
            'Fresh phase/root observations moved')
    for side in ('before', 'after'):
        sample = obs[side]
        require(sample['original_sample_stable'] is True
                and sample['provider_chain_stable'] is True
                and sample['original_v1_before'] == sample['original_v1_after'],
                'Original qualified V1 sample moved')
        root = sample['root_scene_operands']
        require(root['root_scene_chain_stable'] is True
                and root['render_output_basis_read'] is False
                and root['callback_phase_qualified'] is False
                and root['physical_acceptance'] is False
                and root['before'] == root['after'],
                'Root/scene raw operands or scope differs')
        original = sample['original_v1_before']
        require(len(bytes.fromhex(original['controller_b0_c3_raw_hex'])) == 20
                and len(bytes.fromhex(original['entity_3b4_3bb_raw_hex'])) == 8
                and original['pointer_acquisition']['stable_two_pass'] is True,
                'Original controller/model clock words differ')
    return obs

@contextlib.contextmanager
def installed():
    pins = extra_pins()
    original = {k: getattr(base, k) for k in ('WORDS', 'PINS', 'CASES', 'make_plan', 'admit_word_result')}
    reference = {
        'label': 'reference-b3fe', 'candidate': str(base.REFERENCE),
        'candidate_sha256': 'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA',
        'source_pawn_index': 165, 'public_tick': 6988, 'backward_anchor_tick': 7600,
        'source_actor': 'Stone', 'recorded_name': 'Stone',
        'expected_model': 'agents/models/ctm_sas/ctm_sas.vmdl',
        'purpose': 'fresh matched current reference operand diagnostic',
    }
    target = copy.deepcopy(original['CASES'][0])
    target.update(label='candidate-b337', candidate=str(TARGET),
                  candidate_sha256=TARGET_SHA,
                  purpose='fresh failed B337 diagnostic operands; no promotion')
    try:
        base.WORDS = READER
        base.PINS = dict(original['PINS']) | pins
        base.CASES = [reference, target]
        base.make_plan = make_plan
        base.admit_word_result = admit_result
        yield
    finally:
        for name, value in original.items():
            setattr(base, name, value)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='cmd', required=True)
    prep = sub.add_parser('prepare')
    prep.add_argument('--plan', type=Path, required=True)
    prep.add_argument('--output-root', required=True)
    run = sub.add_parser('execute')
    run.add_argument('--plan', type=Path, required=True)
    run.add_argument('--plan-sha256', required=True)
    args = p.parse_args()
    with installed():
        if args.cmd == 'prepare':
            plan = make_plan(args.plan, args.output_root)
            base.write_new(args.plan, plan)
            print(json.dumps({'plan': str(args.plan.resolve()), 'sha256': sha(args.plan),
                              'execute_required': True, 'acceptance': False}))
        else:
            result = base.execute(args.plan, args.plan_sha256)
            print(json.dumps({'result': str(Path(json.loads(args.plan.read_text(encoding='utf-8'))['output_root']) / 'result.json'),
                              'acceptance': False}))

if __name__ == '__main__':
    main()

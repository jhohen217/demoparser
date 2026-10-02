"""Emit a CPU-only raw-tick schedule only after successful native word evidence.

The reset is an explicit observed-native-tick reset, not preservation of the original
absent serialized field. This script never rewrites a DEM or opens a process.
"""
from pathlib import Path
import argparse, csv, datetime, hashlib, importlib.util, json, math, struct, sys

ROOT = Path(__file__).resolve().parents[2]
CP = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
CANDIDATE = ROOT / '.scratch/awp-sequence-age-applied-198f-v1/awp-sequence-age-applied.dem'
DONOR = ROOT / '.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
STREAM = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wB/pawn326-slot-stream.json'
PROOF = ROOT / 'reports/build-transition-14188-20261001/awp-sequence-age-derived-wb326-v3b/proof.json'
TARGET_NET = ROOT / '.scratch/awp-sequence-model-v3-query-run/final-netticks.csv'
DONOR_NET = ROOT / '.scratch/sequence-clock-derived-v1/donor-netticks-6988-7140.csv'
PAUSE = ROOT / 'tools/weapon_zoo/engine_pause_two_pass_14188_v2.py'
READER = ROOT / 'tools/weapon_zoo/read_owned_anim_controller_words_14188_v1.py'
CALLER = ROOT / 'tools/weapon_zoo/run_controller_words_diagnostic_14188_v2.py'
WRITER = ROOT / '.scratch/scheduled-time-ticks-cpu-v1/schedule-entity-fields-time-ticks.exe'
PINS = {
    ROOT / 'tools/weapon_zoo/build_awp_animtime_diagnostic_schedule_14188_v1.py':
        '36E5BC9AF52AFC3FDD3FE1DC8088EC7CF28489A77785EB63CF50C1F3EA065023',
    CANDIDATE: 'AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9',
    DONOR: 'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA',
    STREAM: 'B7BA1019F493418212425F4E0D6F6036CF7A6371F7E82A02DB6C3C4C1F70984C',
    PROOF: 'C182858EE5E1FEE76A1A6D912890FFFB244973D90E9E2A56B220AE58C89A6BCB',
    TARGET_NET: '0A188F4878BF874C0F9DA07DB2DDB709C72842279B7D7BBA3E38327E56FE5BCC',
    DONOR_NET: '2230E124FF98166D4455E23AA8C3BA1085EB749F16E90705A382915CAC2713B7',
    PAUSE: '49BD823E51A9E3C93DEC435E51E194F84DC29B3533CB7B29D1F024B40FFD12B9',
    READER: '9CD9DEC934CE3C91EC827BD7CD1C456C7E5D24F52D91F15BB52A2C4C1CF9FBC5',
    CALLER: 'FF1898B2CB38DEDB708D302194731BE61BA10D4D8F12108E812EB0F022D06518',
    WRITER: '03CFBD13B80319B475B19D962E6BB11383EFD45680CF9331B3EF1B7F53087C5C',
    CP / 'awp-animtime-write-baseline-cpu-review-v1.json': '00ECC6512EE5A797DD72863C1D1F616DB5EA63898BC231E93453FF1E97E5E407',
}
MODEL = 'weapons/models/awp/weapon_snip_awp.vmdl'
BASELINES = {
    Path('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo/gameinfo.gi').resolve():
        '8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621',
    Path('C:/temp/ag2-native-finalization-20260930/lookat.txt').resolve():
        '8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7',
    Path('C:/demoparser/lookat.txt').resolve():
        '7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7',
}

def require(ok, message):
    if not ok: raise ValueError(message)

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def pin(path): return {'path': str(Path(path).resolve()), 'sha256': sha(path)}
def reopen(row):
    path = Path(row['path']); require(sha(path) == row['sha256'].upper(), 'Evidence hash differs: ' + str(path))
    return json.loads(path.read_text(encoding='utf-8-sig'))

def pause_api():
    require(sha(PAUSE) == PINS[PAUSE], 'Pause validator changed')
    spec = importlib.util.spec_from_file_location('animtime_schedule_pause', PAUSE)
    module = importlib.util.module_from_spec(spec); sys.modules[spec.name] = module; spec.loader.exec_module(module)
    return module

def float_word(word):
    raw = bytes.fromhex(word['raw_hex']); require(len(raw) == 4, 'Native float word width differs')
    value = struct.unpack('<f', raw)[0]
    require(word['finite'] is True and math.isfinite(value) and type(word['f32']) is float
            and word['f32'] == value and type(word['u32']) is int
            and word['u32'] == struct.unpack('<I', raw)[0], 'Native float word differs from exact bits')
    return raw, value

def admit_premises(donor, target):
    require(donor['animtime_raw_hex'] == struct.pack('<f', 23356 / 64).hex(),
            'Actual donor AnimTime does not support wire23356 at1/64')
    raw = bytes.fromhex(target['animtime_raw_hex'])
    require(len(raw) == 4, 'Observed target AnimTime raw width differs')
    value = struct.unpack('<f', raw)[0]
    require(type(target['animtime_native_f32']) is float and target['animtime_native_f32'] == value
            and math.isfinite(value) and value >= 0.0, 'Observed target AnimTime must be finite/nonnegative exact F32')
    scaled = value * 64
    require(scaled.is_integer() and 0 <= scaled <= 0xffffffff,
            'Observed target AnimTime is not an exact bounded wire tick at1/64')
    ticks = int(scaled)
    require(struct.pack('<f', ticks / 64) == raw, 'Observed native restore bits differ from exact tick re-decode')
    return ticks

def same_identity(fresh, record):
    return all(fresh[k] == record[k] for k in ('valid', 'handle', 'entity', 'identity')) and all(
        fresh['rtti'][k] == record['rtti'][k] for k in ('name', 'vtable', 'object_suboffset')) and (
        fresh['rtti']['locator'] == record['rtti']['col'])

def admit_fence(fence):
    require(fence['schema'] == 'conversion-lane-read-only-census.14188.v2'
            and fence['occupancy_and_known_baselines_clear'] is True
            and fence['owner_cleanup_proved'] is False and fence['apps'] == [] and fence['ports'] == []
            and fence['latest_all_nvidia_provider_event']['record_id'] == 76277
            and fence['port_scope'] == 'Local OR Remote ports 31339/31341/31402, ALL returned TCP states'
            and fence['collector']['sha256'] == '32ACACB923CFB94DCA0FFA483A1ACA464C5134023701E55C8153B9A11D7B9B28',
            'Full current closed host fence required')
    require(len(fence['baselines']) == 3 and all(b['matches'] is True
            and BASELINES.get(Path(b['path']).resolve()) == b['expected_sha256'] == b['observed_sha256']
            for b in fence['baselines']) and len({b['path'] for b in fence['baselines']}) == 3,
            'All three exact original baselines required')

def admit_case(stage, words, world, session, label, validator):
    target = label == 'candidate-ac605'; demo = CANDIDATE if target else DONOR
    tick, pawn, weapon = (1549, 326, 574) if target else (6988, 165, 493)
    case = stage['case']
    require(case['label'] == label and Path(case['candidate']).resolve() == demo.resolve()
            and case['candidate_sha256'].upper() == PINS[demo]
            and type(case['public_tick']) is int and case['public_tick'] == tick
            and type(case['source_pawn_index']) is int and case['source_pawn_index'] == pawn
            and case.get('recorded_name', case['source_actor']) == ('Srb-011' if target else 'Stone')
            and case['expected_model'] == 'agents/models/ctm_sas/ctm_sas.vmdl',
            'Native case DEM/tick/actor scope differs')
    require(stage.get('diagnostic_error') is None and stage['cleanup_errors'] == []
            and type(stage['owned_exit_code']) is int and stage['owned_exit_code'] == 0
            and stage['cleanup']['normal_finish'] is True and stage['cleanup']['config_restored'] is True,
            'Successful normal-owned native read is required')
    owner = words['owner']; process = world['process']
    require(session['demo_sha256_pin'].upper() == PINS[demo] and Path(session['demo_path']).resolve() == demo.resolve()
            and session['cs2_pid'] is None and session['cs2_exited'] is True and session['lookat_restored'] is True
            and session['pid_released'] == process['pid'] == stage['owner']['cs2_pid']
            and owner['created_utc_ticks'] == process['created_utc_ticks'] == session['expected_process_start_utc_ticks']
            and owner['owner_token'] == process['owner_token'] == session['owner_token'], 'Fresh read/session ownership differs')
    require(words['schema'] == 'owned-native-animation-controller-raw-words.14188.v1'
            and words['acceptance'] is False and words['physical_acceptance'] is False
            and all(type(words[k]) is int and words[k] == 0 for k in
                    ('native_function_calls', 'process_memory_writes', 'images')),
            'Native read-only word receipt required')
    for path in (READER, PAUSE):
        require(words['source_pins'].get(str(path)) == PINS[path], 'Actual native reader source pin differs')
    for path, expected in words['source_pins'].items():
        require(sha(path) == expected.upper(), 'Native source/build/binding changed: ' + path)
    require(words['binding_receipt'] == stage['world_binding'] and stage['words']['raw'] == words,
            'Actual word/binding operands differ')
    brackets = stage['words']['public_tick_bracket']
    require(len(brackets) == 2 and all(type(b['tick']) is int and b['tick'] == tick
            and b['stable_reads'] == [tick, tick] for b in brackets), 'Exact fresh public brackets required')
    observation = words['observation']; validator(observation['observations'])
    require(observation['sampled_state_equal'] is True and observation['engine_pause_qualified'] is True
            and observation['before'] == observation['after'], 'Exact two-pass native words required')
    sample = observation['before']; identity = sample['weapon']; full = identity['handle']
    require(type(full) is int and full not in (0, 0xffffffff) and full & 0x7fff == weapon
            and identity['valid'] is True
            and identity['rtti']['name'] == '.?AVC_WeaponAWP@@' and sample['model'] == MODEL
            and sample['owner']['valid'] is True
            and type(sample['owner']['handle']) is int and sample['owner']['handle'] not in (0, 0xffffffff)
            and sample['owner']['handle'] & 0x7fff == pawn
            and sample['owner']['rtti']['name'] == '.?AVC_CSPlayerPawn@@',
            'Exact fresh AWP/owner/model identity differs')
    record = [r for r in world['after']['world_weapons'] if r['identity']['index'] == weapon]
    require(world['schema'] == 'owned-world-HUD-engine-pause-census.14188.v7' and len(record) == 1
            and same_identity(identity, record[0]['identity'])
            and same_identity(sample['owner'], record[0]['presentation']['owner'])
            and record[0]['presentation']['scene_model_name'] == MODEL
            and record[0]['econ_identity']['item_definition_index'] == 9
            and record[0]['econ_identity']['subclass_id'] == 2473296462, 'Fresh World7 weapon/econ binding differs')
    actor = stage['live_actor']; awp = stage['live_awp_identity']
    require(actor['pawn_index'] == pawn and actor['full_handle'] == sample['owner']['handle']
            and actor['name'] == case.get('recorded_name', case['source_actor']) and actor['model'] == case['expected_model']
            and awp['weapon_index'] == weapon and awp['full_handle'] == full
            and awp['owner_full_handle'] == sample['owner']['handle']
            and awp['item_definition_index'] == 9 and awp['subclass_id'] == 2473296462,
            'Exact case-local actor/econ/full-generation readback differs')
    for row in observation['observations']:
        require(row['context']['owner'] == owner, 'Raw bracket owner differs from successful word receipt')
    raw, value = float_word(sample['float_words']['m_flAnimTime'])
    require(bytes.fromhex(sample['entity_3b4_3bb_raw_hex'])[:4] == raw, 'AnimTime word/raw block differs')
    return {'pid': process['pid'], 'owner': owner, 'public_tick': tick,
            'native_full_handle': full, 'animtime_raw_hex': raw.hex(), 'animtime_native_f32': value,
            'clock_observations': observation['observations'], 'phase_qualified': False}

def build(reference_stage, target_stage, reference_fence, target_fence):
    for path, expected in PINS.items(): require(sha(path) == expected, 'Fixed input changed: ' + str(path))
    validator = pause_api().validate_observations; admitted = {}; evidence = []
    for expected_label, stage_pin, fence_pin in [('reference-b3fe', reference_stage, reference_fence),
                                               ('candidate-ac605', target_stage, target_fence)]:
        stage, fence = reopen(stage_pin), reopen(fence_pin); admit_fence(fence)
        evidence.extend([pin(stage_pin['path']), pin(fence_pin['path'])])
        require(stage['case']['label'] == expected_label, 'Both correct native case partials required')
        rows = [stage['words'], stage['world_binding'],
                {'path': stage['cleanup']['session_path'], 'sha256': stage['cleanup']['session_sha256']}]
        words, world, session = [reopen(row) for row in rows]; evidence.extend(pin(row['path']) for row in rows)
        parse_time = lambda s: datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
        require(parse_time(fence['observed_utc']) >= parse_time(session['cs2_stopped_utc']),
                'Post-host census predates this exact owned exit')
        admitted[stage['case']['label']] = admit_case(stage, words, world, session, stage['case']['label'], validator)
    donor, target = admitted['reference-b3fe'], admitted['candidate-ac605']
    require(donor['pid'] != target['pid'] and donor['owner']['owner_token'] != target['owner']['owner_token'],
            'Distinct fresh owned cases required')
    restore_ticks = admit_premises(donor, target)
    stream = json.loads(STREAM.read_text()); proof = json.loads(PROOF.read_text())
    require(stream['frames'][0]['target_tick'] == 1549 and stream['frames'][0]['source_tick'] == 6988
            and proof['schedule_summary']['donor_to_target_net_tick_offset'] == 90815, 'Pinned packet mapping differs')
    def net(path, tick):
        with path.open(newline='') as f: values = [int(r['net_tick']) for r in csv.DictReader(f) if int(r['demo_tick']) == tick]
        require(len(values) == 1, 'Unique packet net tick required'); return values[0]
    target_net, donor_net = net(TARGET_NET, 1549), net(DONOR_NET, 6988)
    require((target_net, donor_net) == (115176, 24361) and target_net - donor_net == 90815, 'Raw packet clock offset differs')
    schedule = {'writes': [{'tick': tick, 'entity_index': 574, 'class_id': 184, 'serial': 483,
                           'field_path': [0], 'value': {'type': 'timeticks', 'value': value}}
                          for tick, value in [(1549, 23356 + 90815), (1702, restore_ticks)]]}
    return schedule, {'schema': 'native-premise-gated-awp-animtime-schedule.v2', 'native_receipts_verified': True,
        'preserved_zero_only_parent': pin(Path(__file__).with_name('build_awp_animtime_diagnostic_schedule_14188_v1.py')),
        'input_demo': pin(CANDIDATE), 'donor_demo': pin(DONOR), 'writer': pin(WRITER), 'native_cases': admitted,
        'evidence': evidence, 'fixed_pins': [pin(p) for p in PINS], 'packet_offset': 90815,
        'tick_interval_observed_relation': 'Donor native F32 equals raw23356/64 exactly',
        'reset': {'tick': 1702, 'wire_value': restore_ticks, 'native_baseline_observed': target['animtime_native_f32'],
                  'native_baseline_raw_hex': target['animtime_raw_hex'],
                  'explicit_reset': True, 'original_resident_field_absent': True, 'resident_write_identity_preserved': False},
        'dem_write_performed': False, 'apply_authorized': False, 'native_acceptance': False,
        'phase_qualified': False, 'physical_acceptance': False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for role in ('reference', 'target'):
        parser.add_argument('--' + role + '-stage', type=Path, required=True)
        parser.add_argument('--' + role + '-stage-sha256', required=True)
        parser.add_argument('--' + role + '-post-host', type=Path, required=True)
        parser.add_argument('--' + role + '-post-host-sha256', required=True)
    parser.add_argument('--out', type=Path, required=True); args = parser.parse_args()
    output = args.out.resolve(); require(output.is_relative_to((ROOT / '.scratch').resolve()) and not output.exists(), 'Create-new C scratch output required')
    require(not any(p.exists() and (p.is_symlink() or p.is_junction()) for p in [output, *output.parents]), 'Output reparse path refused')
    def row(role, kind):
        name = role + '_' + kind
        return {'path': str(getattr(args, name)), 'sha256': getattr(args, name + '_sha256')}
    schedule, proof = build(row('reference', 'stage'), row('target', 'stage'),
                            row('reference', 'post_host'), row('target', 'post_host'))
    output.mkdir(parents=True)
    for name, value in [('schedule.json', schedule), ('proof.json', proof)]:
        with (output / name).open('x', encoding='utf-8') as f: json.dump(value, f, indent=2, allow_nan=False); f.write('\n')
    print(json.dumps({'schedule': pin(output / 'schedule.json'), 'proof': pin(output / 'proof.json'), 'dem_written': False}))

if __name__ == '__main__': main()

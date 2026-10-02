"""Validate a caller-supplied, fully hash-pinned clean-recovery manifest.

This is diagnostic-context admission only. It does not qualify GPU health,
rendering, or native parity. A manifest may explicitly be historical-only.
"""
from pathlib import Path
import hashlib, json, re

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()

def require(ok, message):
    if not ok:
        raise ValueError(message)

def verify_manifest(manifest_path, manifest_sha256):
    manifest_path = Path(manifest_path)
    require(manifest_path.is_file() and sha(manifest_path) == str(manifest_sha256).upper(),
            'Recovery manifest missing or SHA256 mismatch')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    require(manifest.get('schema') == 'clean-recovery-diagnostic-manifest.14188.v1',
            'Unsupported recovery manifest schema')
    require(manifest.get('admission_status') in ('historical_only','current_closed_recovery'),
            'Recovery manifest admission status is invalid')
    require(manifest.get('qualification_scope') == 'diagnostic_context_only'
            and manifest.get('native_acceptance') is False
            and manifest.get('gpu_health_or_visibility_qualified') is False,
            'Recovery manifest scope must remain diagnostic-only')
    required = {'recovery_result','postflight_census','external_process_before',
                'external_process_after','census_collector','nvidia_event'}
    artifacts = manifest.get('artifacts')
    require(type(artifacts) is dict and set(artifacts) == required,
            'Recovery manifest artifact set differs')
    opened = {}
    for key in sorted(required):
        item = artifacts[key]
        require(type(item) is dict and set(item) == {'path','sha256'}
                and type(item['path']) is str and type(item['sha256']) is str
                and re.fullmatch(r'[0-9A-Fa-f]{64}', item['sha256']) is not None,
                'Malformed manifest artifact: '+key)
        p = Path(item['path'])
        require(p.is_file() and sha(p) == item['sha256'].upper(),
                'Recovery artifact changed: '+key)
        payload = None if key == 'census_collector' else json.loads(p.read_text(encoding='utf-8-sig'))
        opened[key] = (p, payload)
    event_id = manifest.get('expected_nvidia_event_record_id')
    require(type(event_id) is int and event_id > 0, 'Expected NVIDIA event record id missing')
    settings = manifest.get('required_runtime_settings')
    require(settings == {'fps_max':30,'windowed':True,'width':1280,'height':720},
            'Recovery launch settings must be 30fps/windowed/1280x720')

    result = opened['recovery_result'][1]
    post = opened['postflight_census'][1]
    before = opened['external_process_before'][1]
    after = opened['external_process_after'][1]
    collector_path = opened['census_collector'][0]
    event = opened['nvidia_event'][1]
    require(result.get('schema') in ('clean-cs2-recovery-control.v2','clean-cs2-recovery-control.v3')
            and result.get('status') == 'completed_clean_playback_control'
            and result.get('normal_exit') is True and result.get('normal_quit_sent') is True
            and result.get('ownership_ready') is True and result.get('acceptance') is False,
            'Recovery control did not close normally as a non-acceptance diagnostic')
    clocks = result.get('active_playback_clock_evidence',{})
    require(clocks.get('active_clock_observed') is True and clocks.get('sample_count') == 3,
            'Recovery control lacks advancing-clock evidence')
    argv = result.get('argv')
    require(type(argv) is list and '-windowed' in argv and argv[argv.index('-w')+1] == '1280'
            and argv[argv.index('-h')+1] == '720' and argv[argv.index('+fps_max')+1] == '30',
            'Recovery launch argv differs from required settings')
    require(result.get('playback_copy',{}).get('sha256') ==
            '100C1FF95DB3CEEA213B561EBA7AD093D51974709E4008F5E4004C2E5EF506E5',
            'Recovery source demo differs')
    preflight = result.get('preflight',{})
    postflight = result.get('postflight',{})
    require(preflight.get('record_id') == event_id and postflight.get('record_id') == event_id
            and postflight.get('full_census_clear') is True
            and postflight.get('remaining_applications') == 0
            and postflight.get('remaining_endpoints') == 0,
            'Recovery result/census event linkage or closure differs')
    require(post.get('schema') == 'conversion-lane-read-only-census.14188.v2'
            and post.get('latest_all_nvidia_provider_event',{}).get('record_id') == event_id
            and post.get('occupancy_and_known_baselines_clear') is True
            and post.get('apps') == [] and post.get('ports') == [],
            'Pinned postflight census is not clear or event-matched')
    c = post.get('collector',{})
    collector_item = manifest['artifacts']['census_collector']
    require(c.get('path') == collector_item['path'] and c.get('sha256') == collector_item['sha256'].upper(),
            'Postflight census collector does not match pinned source')
    require(before.get('schema') == after.get('schema') == 'clean-recovery-external-process-census.root.v1'
            and before.get('other_capture_candidates') == after.get('other_capture_candidates') == []
            and before.get('preserved_user_gui') == after.get('preserved_user_gui'),
            'External capture process census changed or was occupied')
    require(event.get('schema') in ('conversion-post-material-driver-event.v1','retained-host-nvidia-driver-event.v1')
            and event.get('id') == 153 and event.get('record_id') == event_id
            and any('Error occurred on GPUID: 100' in x for x in event.get('properties',[])),
            'Pinned NVIDIA event evidence differs')
    commands = result.get('commands',[])
    fps = [x for x in commands if x.get('tag') == 'query-fps-max']
    require(len(fps) == 1 and fps[0].get('raw_path')
            and sha(fps[0]['raw_path']) == fps[0].get('raw_sha256'),
            'Recovery fps readback receipt mismatch')
    raw = Path(fps[0]['raw_path']).read_text(encoding='utf-8',errors='replace')
    require(re.search(r'AG2DEAGLE_BEGIN_[0-9a-f]{32}\s+fps_max\s*=\s*30\s+AG2DEAGLE_END_[0-9a-f]{32}',raw) is not None,
            'Recovery fps_max 30 readback not confirmed')
    execution_allowed = manifest.get('admission_status') == 'current_closed_recovery' and manifest.get('execution_allowed') is True
    return {'schema':'clean-recovery-diagnostic-admission.14188.v2',
            'manifest_path':str(manifest_path.resolve()),'manifest_sha256':sha(manifest_path),
            'artifacts':{k:{'path':str(v[0]),'sha256':manifest['artifacts'][k]['sha256'].upper()} for k,v in opened.items()},
            'expected_nvidia_event_record_id':event_id,'recovery_runtime_settings':settings,
            'normal_exit':True,'all_postflight_ports_clear':True,'advancing_clock_observed':True,
            'historical_nv_event':{'id':153,'record_id':event_id,'level':'Error','gpu_id':100,'retained_as_known_observation':True},
            'diagnostic_control_context_qualified':True,'execution_allowed':execution_allowed,
            'execution_scope_note':manifest.get('execution_scope_note',''),
            'gpu_health_or_visibility_qualified':False,'native_acceptance':False}

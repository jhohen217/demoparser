"""Pin and revalidate the closed low-FPS/windowed recovery control for later diagnostics."""
from pathlib import Path
import hashlib,json,re
ROOT=Path('C:/demoparser/DemoWriter')
RESULT=ROOT/'.scratch/clean-cs2-recovery-control-v2-root/result.json'
RESULT_SHA='9DD13BD6AB0F6702206A52FA36DEA55B1E81758EF055EC22AEA0E02D044F3B0F'
POST=ROOT/'.scratch/clean-cs2-recovery-e05477b1b0b981b9-postflight-00.json'
POST_SHA='04F4BEC0837F7ABBE6CBD24BB0219A92430B9B252F7BAC09C5A8BE09A29DE824'
BEFORE=ROOT/'.scratch/clean-recovery-external-process-census-root-v1-before.json'
BEFORE_SHA='1640232BFC2B7809EE60AAB11A513A5A195B784364D2BA8D68949EC90DF11F4E'
AFTER=ROOT/'.scratch/clean-recovery-external-process-census-root-v1-after.json'
AFTER_SHA='BD0415DF9D71A9E09B02413B6D794E9DA08B3A196F2BCFCDAD42A4D034CAC527'
CENSUS=Path('H:/ag2-parity/native-finalization-20260930/clean-cs2-recovery-control-v2/collect_conversion_lane_census_14188_v3_event76274.ps1')
CENSUS_SHA='5BAEF2C268B1C79C1761D626DE990E558AD4F36E920248E28B9D9525F5F98489'
NV_EVENT=ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/material-new-driver-event-76274-root.json'
NV_EVENT_SHA='AA271EE6A1BF888D831CCD861FA9F04C77EAF9A5E41B6C4857128C0E513D1B5C'

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def verify():
    expected={RESULT:RESULT_SHA,POST:POST_SHA,BEFORE:BEFORE_SHA,AFTER:AFTER_SHA,CENSUS:CENSUS_SHA,NV_EVENT:NV_EVENT_SHA}
    for p,h in expected.items(): require(p.is_file() and sha(p)==h,'Recovery admission input changed: '+str(p))
    r=json.loads(RESULT.read_text(encoding='utf-8'));post=json.loads(POST.read_text(encoding='utf-8'))
    b=json.loads(BEFORE.read_text(encoding='utf-8'));a=json.loads(AFTER.read_text(encoding='utf-8'));nv=json.loads(NV_EVENT.read_text(encoding='utf-8'))
    require(r.get('schema')=='clean-cs2-recovery-control.v2' and r.get('status')=='completed_clean_playback_control' and r.get('normal_exit') is True and r.get('normal_quit_sent') is True and r.get('ownership_ready') is True and r.get('acceptance') is False,'Closed recovery control did not complete normally')
    require(r.get('active_playback_clock_evidence',{}).get('active_clock_observed') is True and r['active_playback_clock_evidence'].get('sample_count')==3,'Recovery control lacked advancing-clock observation')
    argv=r.get('argv');require(type(argv) is list and '-windowed' in argv and argv[argv.index('-w')+1]=='1280' and argv[argv.index('-h')+1]=='720' and argv[argv.index('+fps_max')+1]=='30','Recovery launch settings differ')
    require(r.get('playback_copy',{}).get('sha256')=='100C1FF95DB3CEEA213B561EBA7AD093D51974709E4008F5E4004C2E5EF506E5','Recovery source demo differs')
    require(r.get('preflight',{}).get('record_id')==76274 and r.get('postflight',{}).get('record_id')==76274 and r['postflight'].get('full_census_clear') is True and r['postflight'].get('remaining_applications')==0 and r['postflight'].get('remaining_endpoints')==0,'Recovery census linkage/closure differs')
    require(post.get('schema')=='conversion-lane-read-only-census.14188.v2' and post.get('latest_all_nvidia_provider_event',{}).get('record_id')==76274 and post.get('occupancy_and_known_baselines_clear') is True and post.get('apps')==[] and post.get('ports')==[],'Pinned postflight census is not clear')
    c=post.get('collector',{});require(c.get('path')==str(CENSUS) and c.get('sha256')==CENSUS_SHA,'Postflight collector is not event76274 census source')
    require(b.get('schema')==a.get('schema')=='clean-recovery-external-process-census.root.v1' and b.get('other_capture_candidates')==a.get('other_capture_candidates')==[] and b.get('preserved_user_gui')==a.get('preserved_user_gui'),'External capture process census changed or is occupied')
    require(nv.get('schema')=='conversion-post-material-driver-event.v1' and nv.get('id')==153 and nv.get('record_id')==76274 and nv.get('level')=='Error' and 'Error occurred on GPUID: 100' in nv.get('properties',[]),'Expected historical NVIDIA event evidence differs')
    cmds=r.get('commands',[]);fps=[x for x in cmds if x.get('tag')=='query-fps-max'];require(len(fps)==1 and fps[0].get('raw_path') and sha(fps[0]['raw_path'])==fps[0].get('raw_sha256'),'Recovery fps query raw receipt mismatch')
    raw=Path(fps[0]['raw_path']).read_text(encoding='utf-8',errors='replace');require(re.search(r'AG2DEAGLE_BEGIN_[0-9a-f]{32}\s+fps_max\s*=\s*30\s+AG2DEAGLE_END_[0-9a-f]{32}',raw) is not None,'Recovery fps_max 30 readback not confirmed')
    return {'schema':'clean-recovery-diagnostic-admission.14188.v1','recovery_result_path':str(RESULT),'recovery_result_sha256':RESULT_SHA,'postflight_census_path':str(POST),'postflight_census_sha256':POST_SHA,'event76274_census_source':str(CENSUS),'event76274_census_source_sha256':CENSUS_SHA,'known_nvidia_event_path':str(NV_EVENT),'known_nvidia_event_sha256':NV_EVENT_SHA,'external_process_census_before_sha256':BEFORE_SHA,'external_process_census_after_sha256':AFTER_SHA,'recovery_runtime_settings':{'fps_max':30,'windowed':True,'width':1280,'height':720},'normal_exit':True,'all_postflight_ports_clear':True,'advancing_clock_observed':True,'historical_nv_event':{'id':153,'record_id':76274,'level':'Error','gpu_id':100,'retained_as_known_observation':True},'gpu_health_or_visibility_qualified':False,'diagnostic_control_context_qualified':True,'native_acceptance':False}

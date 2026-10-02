"""Diagnostic identity selector using reciprocal names and the additive V2 clock report."""
import hashlib,json,importlib.util,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
NAMES=ROOT/'tools/weapon_zoo/read_owned_controller_names_14188_v3.py'
NAMES_SHA='9A5EF9540ED66E75E7F4DF3CB25018259FBDA6F7F7AF32DEDF06F70E4D58E6B5'
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
PAUSE_HELPER=ROOT/'tools/weapon_zoo/engine_pause_two_pass_14188_v2.py'
PAUSE_HELPER_SHA='49BD823E51A9E3C93DEC435E51E194F84DC29B3533CB7B29D1F024B40FFD12B9'

def pause_api():
    require(sha(PAUSE_HELPER)==PAUSE_HELPER_SHA,'Qualified pause helper changed')
    spec=importlib.util.spec_from_file_location('named_selector_engine_pause_api',PAUSE_HELPER)
    module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
    return module

def admit_names(r,target,data):
    require(r.get('schema')=='owned-reciprocal-controller-name-census.14188.v3' and r.get('native_calls_or_writes') is False and r.get('two_pass_equal') is True,'Reciprocal census not qualified')
    process=r['process'];require(process['pid']==data['cs2_pid'] and process['created_utc_ticks']==data['expected_process_start_utc_ticks'] and process['owner_token']==data['owner_token'],'Name census belongs to another owner')
    require(sha(NAMES)==NAMES_SHA and r.get('sources',{}).get(str(NAMES))==NAMES_SHA,'Name producer source differs')
    for p,h in r['sources'].items():require(sha(p)==h,'Name evidence source changed: '+p)
    require(r['before']==r['after'] and len(r['after'])==1,'One stable exact target name required');row=r['after'][0]
    pawn=row['pawn'];h=pawn['handle'];controller=row['controller'];ch=controller['handle']
    require(pawn.get('valid') is True and pawn['rtti']['name']=='.?AVC_CSPlayerPawn@@' and type(h) is int and h not in (0,0xfffffffe,0xffffffff) and h&0x7fff==target,'Exact target pawn handle differs')
    require(controller.get('valid') is True and controller['rtti']['name']=='.?AVCCSPlayerController@@' and type(ch) is int and ch not in (0,0xfffffffe,0xffffffff),'Controller full identity absent')
    require(row['reciprocal_pawn_handles']=={'m_hPawn':h,'m_hPlayerPawn':h},'Controller reciprocal handles differ')
    name=row['name'];require(type(name) is str and 0<len(name.encode('utf-8'))<128 and not any(ord(c)<32 or c in '";\\\r\n' for c in name),'Unsafe exact name')
    require(row['name_utf8_hex']==name.encode('utf-8').hex() and row['spec_player_argument']=='"'+name+'"' and row['command_dispatched'] is False,'Exact UTF8 name evidence differs')
    proof=r['engine_pause_two_pass'];helper=pause_api()
    require(proof.get('schema')=='qualified-engine-pause-two-pass-identity-diagnostic.14188.v2'
            and proof.get('before')==r['before'] and proof.get('after')==r['after']
            and proof.get('two_pass_equal') is True and proof.get('sampled_state_equal') is True
            and proof.get('native_function_calls')==0 and proof.get('process_memory_writes')==0
            and proof.get('additional_collector_passes')==0 and proof.get('public_demo_tick') is None
            and proof.get('diagnostic_only') is True and proof.get('callback_phase_proven') is False
            and proof.get('pose_or_visibility_accepted') is False,
            'Name engine/two-pass proof differs')
    require(proof.get('source_pins')==helper.verify(), 'Name pause proof source pins differ')
    require(all(r['sources'].get(p)==h for p,h in proof['source_pins'].items()),'Name proof/source join differs')
    verified=helper.validate_observations(proof['observations'])
    require(proof.get('engine_pause_qualified') is True and verified['engine_pause_qualified'] is True
            and proof.get('client_pointer_stable') is True and verified['client_pointer_stable'] is True
            and type(proof.get('strict_client_cursor_equal')) is bool
            and proof['strict_client_cursor_equal']==verified['strict_client_cursor_equal']
            and r['strict_client_cursor_equal']==verified['strict_client_cursor_equal']
            and proof.get('original_strict_guard_would_reject')==verified['original_strict_guard_would_reject']
            and proof.get('original_strict_rejection_reasons')==verified['original_strict_rejection_reasons']
            and r.get('original_strict_guard_would_reject')==verified['original_strict_guard_would_reject']
            and r.get('original_strict_rejection_reasons')==verified['original_strict_rejection_reasons'],
            'Name pause/strict-clock result differs')
    require(all(row['context']['owner']=={k:v for k,v in process.items() if k!='pid'} for row in proof['observations']),
            'Name pause proof belongs to another owner')
    require(r['raw_clock_bracket']==[row['client_after'] for row in proof['observations']],
            'Name raw clock/proof join differs')
    return row
def select(nc,tick,target,sess,out,names,observe,exact_tick,write,*,attempt_label=None):
    require(type(target) is int and 0<target<32768,'Explicit target index required')
    sess.assert_owned();before=exact_tick(nc,tick);evidence=names();row=admit_names(evidence,target,sess.data);exact_tick(nc,tick)
    command=['spec_player '+row['spec_player_argument'],'spec_mode 3'];record={'target_index':target,'pawn_full_handle':row['pawn']['handle'],'controller_full_handle':row['controller']['handle'],'name':row['name'],'commands':command,'selection_transactions':0,'before':before,'name_census':evidence,'diagnostic_identity_only':True,'pose_or_visibility_accepted':False,'acceptance':False}
    require(attempt_label is None or type(attempt_label) is str and attempt_label.isalnum() and len(attempt_label)<=40,'Unsafe selection label')
    path=Path(out)/('named-selector-'+str(tick)+'-'+str(target)+(('-'+attempt_label) if attempt_label else '')+'.json');require(not path.exists(),'Named selection attempt already recorded')
    write(path.with_name(path.stem+'-before.json'),record)
    try:
        sess.assert_owned();record['selection_transactions']=1;record['reply']=nc.command(command,timeout=8);write(path.with_name(path.stem+'-reply.json'),record)
        sess.assert_owned();record['after']=exact_tick(nc,tick);a=observe('named-after-a');b=observe('named-after-b')
        require(a['observer_camera']==b['observer_camera'] and a['desired_target_identity']==b['desired_target_identity'],'Typed camera/target changed between readbacks')
        wanted=a['desired_target_identity'];require(wanted['handle']==row['pawn']['handle'] and wanted['entity']==row['pawn']['entity'] and wanted['identity']==row['pawn']['identity'],'Selected desired full generation changed')
        obs=b['observer_camera']['local_current_pawn']['observer'];require(obs.get('mode_u8')==3 and obs.get('target',{}).get('handle')==row['pawn']['handle'],'Named chase selection did not reach exact target/mode3')
        exact_tick(nc,tick);sess.assert_owned();record['typed_after']=[a,b];record['identity_diagnostic_admitted']=True;return record
    except BaseException as ex:record['failure']={'type':type(ex).__name__,'message':str(ex)};raise
    finally:write(path,record)

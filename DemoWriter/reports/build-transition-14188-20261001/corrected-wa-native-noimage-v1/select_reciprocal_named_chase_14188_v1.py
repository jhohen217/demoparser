"""One explicit spec_player transaction, admitted by reciprocal current names."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
NAMES=ROOT/'tools/weapon_zoo/read_owned_controller_names_14188_v1.py'
NAMES_SHA='F9B1673983676CD2AF22EF05A592A040526CF2EC339F46F15E39DF6DC4386136'
def require(ok,message):
    if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def admit_names(r,target,data):
    require(r.get('schema')=='owned-reciprocal-controller-name-census.14188.v1' and r.get('native_calls_or_writes') is False and r.get('two_pass_equal') is True,'Reciprocal census not qualified')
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
    clocks=r['raw_clock_bracket'];require(len(clocks)==3 and all({k:v for k,v in c.items() if k!='client_frame'}=={k:v for k,v in clocks[0].items() if k!='client_frame'} for c in clocks),'Name census native cursor moved')
    return row
def select(nc,tick,target,sess,out,names,observe,exact_tick,write,*,attempt_label=None):
    require(type(target) is int and 0<target<32768,'Explicit target index required')
    sess.assert_owned();before=exact_tick(nc,tick);evidence=names();row=admit_names(evidence,target,sess.data);exact_tick(nc,tick)
    command=['spec_player '+row['spec_player_argument'],'spec_mode 3'];record={'target_index':target,'pawn_full_handle':row['pawn']['handle'],'controller_full_handle':row['controller']['handle'],'name':row['name'],'commands':command,'selection_transactions':0,'before':before,'name_census':evidence,'acceptance':False}
    require(attempt_label is None or type(attempt_label) is str and attempt_label.isalnum() and len(attempt_label)<=40,'Unsafe selection label')
    path=Path(out)/('named-selector-'+str(tick)+'-'+str(target)+(('-'+attempt_label) if attempt_label else '')+'.json');require(not path.exists(),'Named selection attempt already recorded')
    write(path.with_name(path.stem+'-before.json'),record)
    try:
        sess.assert_owned();record['selection_transactions']=1;record['reply']=nc.command(command,timeout=8);write(path.with_name(path.stem+'-reply.json'),record)
        sess.assert_owned();record['after']=exact_tick(nc,tick);a=observe('named-after-a');b=observe('named-after-b')
        require(a['observer_camera']==b['observer_camera'] and a['desired_target_identity']==b['desired_target_identity'],'Typed camera/target changed between readbacks')
        wanted=a['desired_target_identity'];require(wanted['handle']==row['pawn']['handle'] and wanted['entity']==row['pawn']['entity'] and wanted['identity']==row['pawn']['identity'],'Selected desired full generation changed')
        obs=b['observer_camera']['local_current_pawn']['observer'];require(obs.get('mode_u8')==3 and obs.get('target',{}).get('handle')==row['pawn']['handle'],'Named chase selection did not reach exact target/mode3')
        exact_tick(nc,tick);sess.assert_owned();record['typed_after']=[a,b];record['qualified']=True;return record
    except BaseException as ex:record['failure']={'type':type(ex).__name__,'message':str(ex)};raise
    finally:write(path,record)

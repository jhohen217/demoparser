"""Closed two-session, twenty-pawn default-root proof. Never applies a DEM.

Raw positive-zero XYZ is required at1548 and2548 on every exact generation.
Public ticks come only from original external exact_tick dictionary brackets.
Native angles are diagnostics; recipient resident encoded yaw remains separate.
"""
import argparse
import json
import math
import struct
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import read_owned_generated_body_state_14188_v1 as reader

require=reader.require
sha=reader.sha

def typed_f32(hex_bytes,decoded,label):
    require(type(hex_bytes) is str and len(hex_bytes)==24,'Invalid raw '+label+' width')
    raw=bytes.fromhex(hex_bytes);values=list(struct.unpack('<3f',raw))
    require(type(decoded) is list and len(decoded)==3 and all(type(v) is float for v in decoded) and all(math.isfinite(v) for v in values)
            and decoded==values,'Raw/typed '+label+' mismatch/nonfinite')
    return raw

def validate_rows(raw,contract):
    actors=reader.contract_check(contract)
    require(raw['schema']==reader.SCHEMA_NAME and raw['candidate_sha256']==contract['candidate_sha256']
            and raw['public_tick'] is None and raw['native_function_calls']==0
            and raw['process_memory_writes']==0 and raw['images']==0 and raw['acceptance'] is False,
            'Raw batch source/scope differs')
    proof=raw['engine_pause_two_pass'];reader.helper.validate_observations(proof['observations'])
    require(raw['before']==raw['after']==proof['before']==proof['after'] and len(raw['before'])==10,
            'Twenty-scope batch is not exactly two equal ten-actor passes')
    require(proof['sampled_state_equal'] is True and proof['engine_pause_qualified'] is True,'Engine/state qualification absent')
    result=[]
    for expected,row in zip(actors,raw['before']):
        require(all(row[k]==expected[k] for k in ('entity','class_id','serial','full_handle','model','manifest_bone_count')),
                'Batch actor scope/model/generation differs')
        require(type(row['full_handle']) is int and row['full_handle']==(expected['serial']<<15)|expected['entity'],
                'Full native generation differs')
        identity=row['identity'];require(identity['valid'] is True and identity['handle']==row['full_handle']
                and identity['handle']&0x7fff==row['entity'] and identity['rtti']['name']==reader.base.PAWN_RTTI
                and identity['rtti']['object_suboffset']==0,'Actual pawn identity differs')
        require(row['scene_owner']==identity['entity'] and row['scene_parent']=='0x0'
                and row['body_component_rtti']['name']==reader.base.BODY_COMPONENT_RTTI
                and row['body_component_rtti']['object_suboffset']==0,'Body/scene identity differs')
        pair=reader.base.SCENE_TYPES.get(row['scene_rtti']['name'])
        client=proof['observations'][0]['context']['modules']['client.dll'][0]
        require(pair is not None and row['scene_rtti']['object_suboffset']==0
                and int(row['scene_rtti']['vtable'],0)-client==pair[0]
                and int(row['scene_rtti']['locator'],0)-client==pair[1],'Exact scene primary RTTI differs')
        for key in ('body_component','scene','model_name_pointer'):
            pointer=int(row[key],0);require(0x10000<pointer<=0x7fffffffffff,'Invalid retained '+key)
            if key!='model_name_pointer':require(pointer%8==0,'Unaligned retained '+key)
        typed_f32(row['m_angRotation_raw_hex'],row['m_angRotation_f32'],'angles')
        offsets=typed_f32(row['model_state_root_offsets_raw_hex'],row['model_state_root_offsets_f32'],'XYZ')
        require(offsets==bytes(12),'Measured offsets must be exact positive-zero raw words; absent/-0/nonzero is not qualified')
        reset=row['root_offset_reset_serial_u32']
        require(type(reset) is int and 0<=reset<=0xffffffff
                and len(row['root_offset_reset_serial_raw_hex'])==8
                and struct.unpack('<I',bytes.fromhex(row['root_offset_reset_serial_raw_hex']))[0]==reset,'Reset serial raw/typed differs')
        result.append({'entity':expected['entity'],'class_id':41,'serial':expected['serial'],
                       'full_handle':expected['full_handle'],'model':expected['model'],
                       'XYZ_raw_hex':offsets.hex(),'native_angles_raw_hex':row['m_angRotation_raw_hex'],
                       'native_angles_not_wire_restore':True})
    return result

def exact_public_bracket(bracket,tick):
    require(type(bracket) is list and len(bracket)==2,'Two original external tick brackets required')
    for row in bracket:
        require(type(row) is dict and type(row.get('tick')) is int and row['tick']==tick
                and type(row.get('stable_reads')) is list and len(row['stable_reads'])==2
                and all(type(t) is int and t==tick for t in row['stable_reads']),
                'Original external typed exact_tick bracket differs')

def host_clear(host):
    require(host['schema']=='conversion-lane-read-only-census.14188.v2' and host['apps']==[] and host['ports']==[]
            and host['occupancy_and_known_baselines_clear'] is True
            and host['port_scope']=='Local OR Remote ports 31339/31341/31402, ALL returned TCP states'
            and host['latest_all_nvidia_provider_event']['record_id']==76277,'Full current host fence not clear')
    require(len(host['baselines'])==3 and all(r['matches'] is True and r['expected_sha256']==r['observed_sha256'] for r in host['baselines']),
            'Baseline fence restoration differs')
    fixed={str(reader.owned.GAME/'csgo/gameinfo.gi'):'8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621',
           str(Path('C:/temp/ag2-native-finalization-20260930/lookat.txt')):'8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7',
           str(Path('C:/demoparser/lookat.txt')):'7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7'}
    require({str(Path(r['path'])):r['expected_sha256'] for r in host['baselines']}==fixed,
            'Fixed baseline path/hash fence differs')

def qualify(result_path,result_sha,plan_path,plan_sha,contract_path,contract_sha):
    for path,digest in ((result_path,result_sha),(plan_path,plan_sha),(contract_path,contract_sha)):
        require(sha(path)==digest.upper(),'Admission input pin changed: '+str(path))
    result=json.loads(Path(result_path).read_text());plan=json.loads(Path(plan_path).read_text());contract=json.loads(Path(contract_path).read_text())
    actors=reader.contract_check(contract)
    require(result['schema']=='owned-controller-words-diagnostic-run.14188.v3'
            and result['normal_owned_cleanup'] is True and result['images']==0 and result['native_calls']==0
            and result['process_memory_writes']==0 and result['acceptance'] is False,'Closed read-only run scope differs')
    require(result['plan_sha256']==plan_sha.upper() and result['inputs']==plan['inputs'],'Actual run/plan source binding differs')
    require(all(sha(p)==h.upper() for p,h in plan['inputs'].items()),'Frozen runner inputs changed')
    host_clear(result['host_before']);host_clear(result['host_after'])
    require(len(result['cases'])==2,'Exactly two fresh boundary sessions required')
    qualified=[];owners=[]
    for tick,case in zip((1548,2548),result['cases']):
        require(case['case']['public_tick']==tick and type(case['case']['public_tick']) is int
                and case['case']['candidate_sha256']==contract['candidate_sha256'],'Boundary/candidate scope differs')
        words=case['words'];exact_public_bracket(words['public_tick_bracket'],tick)
        require(sha(words['path'])==words['sha256'] and json.loads(Path(words['path']).read_text())==words['raw'],
                'Raw batch archive differs from retained receipt')
        raw=words['raw'];require(raw['contract_sha256']==contract_sha.upper(),'Reader contract pin differs')
        require(raw['sources'].get(str(Path(reader.__file__).resolve()))==sha(reader.__file__), 'Actual generic reader source pin absent/changed')
        require(all(sha(p)==h.upper() for p,h in raw['sources'].items()),'Raw current reader/proof inputs changed')
        owner=case['owner'];cleanup=case['cleanup'];process=raw['process']
        require(type(case['owned_exit_code']) is int and case['owned_exit_code']==0 and case['cleanup_errors']==[]
                and cleanup['normal_finish'] is True and cleanup['config_restored'] is True,'Owned normal cleanup absent')
        require(process['pid']==owner['cs2_pid']==cleanup['owned_pid_released']
                and process['created_utc_ticks']==owner['expected_process_start_utc_ticks']
                and process['owner_token']==owner['owner_token'],'Fresh native reader/owner birth/token binding differs')
        require(sha(cleanup['session_path'])==cleanup['session_sha256'],'Closed session pin changed')
        session=json.loads(Path(cleanup['session_path']).read_text())
        require(session['cs2_exited'] is True and session['cs2_pid'] is None
                and session['expected_process_start_utc_ticks']==process['created_utc_ticks']
                and session['owner_token']==process['owner_token'],'Session exact ownership/exit differs')
        context=raw['engine_pause_two_pass']['observations'][0]['context']['owner']
        require(context['created_utc_ticks']==process['created_utc_ticks'] and context['owner_token']==process['owner_token'],
                'Engine bracket owner differs from closed session')
        owners.append((process['pid'],process['created_utc_ticks'],process['owner_token']))
        qualified.extend({'public_tick':tick,**r} for r in validate_rows(raw,contract))
    require(owners[0]!=owners[1] and owners[0][2]!=owners[1][2],'Boundaries must be separate fresh owned sessions')
    require(len(qualified)==20,'Exactly twenty qualified pawn-boundary samples required')
    return {'schema':'generated-body-native-positive-zero-qualification.14188.v1','native_zero_qualified':True,
            'boundary_ticks':[1548,2548],'rows':qualified,'candidate_sha256':contract['candidate_sha256'],
            'input_pins':{str(Path(p).resolve()):h.upper() for p,h in ((result_path,result_sha),(plan_path,plan_sha),(contract_path,contract_sha))},
            'DEM_written':False,'acceptance':False,'physical_acceptance':False,'native_angles_used_as_wire_restore':False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('result','plan','contract'):
        p.add_argument('--'+name,type=Path,required=True);p.add_argument('--'+name+'-sha256',required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    reader.helper.raw.safe.safe_output(a.output)
    result=qualify(a.result,a.result_sha256,a.plan,a.plan_sha256,a.contract,a.contract_sha256)
    with a.output.open('x') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({'output':str(a.output),'sha256':sha(a.output),'acceptance':False}))

if __name__=='__main__':main()

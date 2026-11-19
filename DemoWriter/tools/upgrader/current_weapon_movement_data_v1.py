"""Read installed weapon speed pairs systematically, without extracting assets."""
import argparse
import json
import math
from pathlib import Path
import struct
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import vpk_entries,read_vpk_entry
from .numeric_report_io_v3 import document
from tools.weapon_zoo.catalog import _root_records,_direct_fields

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--library',type=Path,required=True);p.add_argument('--native-control',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase metadata required');io.ordinary_path(a.out.parent,(io.SCRATCH,))
    exe=a.library/'Source2Viewer-CLI.exe';references=[io.opened(a.library/n,roots=(a.library,))[0]for n in('Source2Viewer-CLI.exe','ValveResourceFormat.dll','ValveKeyValue.dll')]
    vpk=io.GAME/'csgo/pak01_dir.vpk';vr=io.pin(vpk);entries,start=vpk_entries(vpk.read_bytes());asset='scripts/weapons.vdata_c';_,resource=read_vpk_entry(vpk,start,entries[asset])
    run=subprocess.run([str(exe),'-i',str(vpk),'-f',asset,'-b','DATA'],capture_output=True,check=True,timeout=60)
    io.require(0<len(run.stdout)<=2*1024**2,'Bounded in-memory installed VData required')
    selected=[];skipped=[]
    for key,block in _root_records(run.stdout.decode('utf8')):
        fields=_direct_fields(block);name=fields.get('m_szName')
        if not(key.startswith('weapon_')or isinstance(name,str)and name.startswith('weapon_')):continue
        pair=fields.get('m_flMaxSpeed')
        if pair is None:skipped.append(dict(root=key,name=name,reason='No explicit resolved speed pair in installed DATA'));continue
        scalar=type(pair)in(int,float)and math.isfinite(pair)
        io.require(scalar or type(pair)is list and len(pair)==2 and all(type(v)in(int,float)and math.isfinite(v)for v in pair),
            'Exact finite installed scalar or two-mode speed value required: '+key)
        numbers=[pair]if scalar else pair
        selected.append(dict(root=key,name=name,engine_class=fields.get('_class'),base=fields.get('_base'),
            speed_value_shape='scalar'if scalar else'two_modes',maxspeed_scalar=pair if scalar else None,
            maxspeed_by_mode=None if scalar else pair,positive_speed_value=all(0<v<=1000 for v in numbers),attack_movespeed_factor=fields.get('m_flAttackMovespeedFactor'),
            item_def_index=int(key)if key.isdecimal()else None))
    cr,control=document(a.native_control);io.require(control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0,'Closed genuine native control required')
    ak=[r for r in selected if r['root']=='weapon_ak47'];io.require(len(ak)==1 and ak[0]['maxspeed_by_mode']==[215.,215.],'Exact installed AK base-speed pair required')
    native=[r for w in control['live_server_recoil']['windows']for r in w['rows']]
    io.require(all(struct.unpack_from('<f',bytes.fromhex(r['state_hex']),0xa0)[0]==r['values']['maxspeed']==ak[0]['maxspeed_by_mode'][0]for r in native),'Every original native AK maximum must match installed data')
    io.require(io.pin(vpk)==vr and all(io.opened(r['path'],roots=(a.library,))[0]==r for r in references),'Installed metadata reader/resource changed')
    result=dict(schema='current-weapon-movement-data.v1',producer=io.pin(__file__),vpk=vr,resource=dict(path=asset,**resource),readers=references,
        entries=selected,skipped=skipped,base_data_only=True,native_ak_control=cr,native_ak_maxspeed_comparisons=len(native),native_ak_maxspeed_exact=True,
        raw_export_retained=False,assets_extracted=False,source_movement_service_maximum_used=False,
        dynamic_mode_and_action_speed_rule_qualified=False,all_weapon_native_semantics_qualified=False,source_physical_velocity_derived=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),entries=len(selected),skipped=len(skipped),native_ak_exact=len(native))))

if __name__=='__main__':main()

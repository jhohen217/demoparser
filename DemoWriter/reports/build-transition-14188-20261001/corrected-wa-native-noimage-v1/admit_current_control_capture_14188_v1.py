"""Admission for existing closed current-build genuine SourceTV recordings.
Recorded handles are evidence only; fresh live typed owner/handles remain required.
"""
import hashlib,json,csv,re
from pathlib import Path
CURRENT={'client':'9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D','server':'3541E46A3193FCF1151E97CE19CD4DAF86C5FDB2889033C2BAB1D4CC7F555B9C','engine2':'D51F38D013ADC2E97448116E0FE3BDDB31CF2340A18C353D3CE46AABA520D712'}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def admit(proof,proof_sha,demo,demo_sha):
    require(sha(proof)==proof_sha.upper(),'Control proof pin differs');q=json.loads(Path(proof).read_text())
    require(q.get('schema')=='current-closed-sourceTV-control.14188.v1','Wrong closed control schema')
    for v in q['inputs']:require(sha(v['path'])==v['sha256'],'Control evidence changed: '+v['path'])
    r=json.loads(Path(q['original_result']['path']).read_text());require(sha(q['original_result']['path'])==q['original_result']['sha256'],'Original control result changed')
    require(all(r['pins'].get(k)==v for k,v in CURRENT.items()),'Control was not produced by exact current build')
    c=r['cleanup'];require(c.get('pass') is True and c.get('owned_normal_exit') is True and type(c.get('owned_exit_code')) is int and c['owned_exit_code']==0,'Control native process did not close normally')
    require(c['metamod_restore_exit']==c['probe_restore_exit']==0 and c['gameinfo_original'] is True and c['lookat_restored'] is True and c['staged_demo_removed'] is True and not c['cs2_remaining'] and not c['probe_addons_remaining'],'Control restoration incomplete')
    f=c['current_host_fence'];require(f['clear'] is True and not f['apps'] and not f['ports'] and all(x['matches'] is True for x in f['files']),'Control closure fence incomplete')
    require(c['probe_unload']['passed'] is True and all(x.get('pass') is True for x in r['checks'].values()),'Control replay/gates did not all pass')
    w=r['checks']['whole_replay'];require(w['finished'] is True and w['unmapped']==[] and len(w['players'])==10 and len({x['old_pawn'] for x in w['players']})==10 and all(x['unmapped_selects']==0 for x in w['players']),'Control replay was incomplete')
    d=w['demo'];require(Path(d['path'])==Path(demo) and d['sha256']==demo_sha.upper()==sha(demo),'Control DEM differs from completed run')
    require(q['recorded_actor']['index']>0 and q['recorded_actor']['controller_index']>0 and q['recorded_actor']['native_handle_namespace']=='fresh readback required','Recorded/live handle namespace not explicit')
    require(q['active_control']['public_ticks']==list(range(q['active_control']['public_ticks'][0],q['active_control']['public_ticks'][-1]+1)) and len(q['active_control']['public_ticks'])>=3,'Three contiguous control ticks required')
    with Path(q['pose_csv']['path']).open(newline='') as f:rows=list(csv.DictReader(f))
    ticks=q['active_control']['public_ticks'];selected=[x for x in rows if int(x['tick']) in ticks]
    require([int(x['tick']) for x in selected]==ticks and all(int(x['active_weapon_handle'])==q['active_control']['recorded_active_handle'] for x in selected),'Captured control does not keep one active generation across all ticks')
    require(q['recorded_actor']['name']==r['bot_names'][str(q['recorded_actor']['source_pawn'])],'Native/recorded roster name differs')
    inventory=Path(q['inventory']['path']).read_text();a=q['active_control'];actor=q['recorded_actor']
    line='MULTI_INVENTORY old_pawn='+str(actor['source_pawn'])+' bot='+actor['name']+' entity='+str(a['recorded_weapon_entity'])+' designer='+a['designer']+' full_handle='
    matches=[x for x in inventory.splitlines() if line in x]
    require(len(matches)==1 and 'subclass='+str(a['subclass_id'])+' ' in matches[0] and 'item_def='+str(a['native_inventory_item_definition'])+' ' in matches[0] and 'identity_ok=1' in matches[0],'Native inventory control identity differs')
    require(a['allowed_live_item_definitions']==[a['native_inventory_item_definition']],'Unqualified runtime item alias')
    def raw(suffix):
        matches=[x for x in q['inputs'] if Path(x['path']).name==suffix];require(len(matches)==1,'Missing exact field-source proof')
        t=Path(matches[0]['path']).read_text();require(str(Path(demo)) in t,'Field proof belongs to different DEM');return t
    def scalar(suffix,label,kind,expected):
        values=re.findall(re.escape(label)+r'\s+'+kind+r'\((\d+)\)',raw(suffix));require(values and set(map(int,values))=={expected},'Recorded field/source identity differs: '+label)
    # The writer labels the exact recorded entities; no native handle index mask
    # is applied to these SourceTV namespace handles.
    scalar('b-pawn330-controller.txt','CCSPlayerPawn.m_hController','U32',actor['recorded_controller_handle'])
    scalar('b-controller15-pawn.txt','CCSPlayerController.m_hPlayerPawn','U32',actor['recorded_pawn_handle'])
    scalar('b-pawn330-model.txt','CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel','U64',actor['model_resource_id'])
    scalar('b-pawn330-active-c4.txt','CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon','U32',a['recorded_active_handle'])
    scalar('b-weapon144-subclass.txt','CC4.m_nSubclassID','U32',a['subclass_id'])
    scalar('b-weapon144-outer.txt','CC4.m_hOuter','U32',a['recorded_active_handle'])
    require('entity '+str(actor['index'])+', ticks' in raw('b-pawn330-controller.txt') and 'entity '+str(actor['controller_index'])+', ticks' in raw('b-controller15-pawn.txt'),'Recorded index declaration differs')
    names=re.findall(r'CCSPlayerController\.m_iszPlayerName\s+String\("([^"]+)"\)',raw('b-controller15-name.txt'));require(names and set(names)=={actor['name']},'Recorded controller name differs')
    return q

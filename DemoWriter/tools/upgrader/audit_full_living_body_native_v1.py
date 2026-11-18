"""Check a complete living-pawn diagnostic against source and resident wire data.

This checks admission, identity, attachment and finite native cached poses. It
does not claim original pose accuracy, outgoing FP timing, or rendered output.
"""
import argparse
import collections
import json
import math
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .native_pose_repeatability_v1 import samples,pose_errors
from .timing_signal_deltas_v1 import expand_signals


MODELS={7:'weapons/models/ak47/weapon_rif_ak47.vmdl',
        49:'weapons/models/c4/weapon_c4.vmdl',
        59:'weapons/models/knife/knife_default_t/weapon_knife_default_t.vmdl'}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('plan','construction','native','prefix-native','out'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    pr,plan=io.document(a.plan);cr,construction=io.document(a.construction)
    build_ref,build_plan=io.document(construction['plan']['path'])
    io.require(build_ref==construction['plan'],'Construction plan changed')
    nr,native=document(a.native);old_ref,old=document(a.prefix_native)
    sr,signals=io.document(plan['source_signals']['path'])
    io.require(sr==plan['source_signals'],'Original neutral signals changed')
    wanted=set(plan['ticks']);ticks=sorted(wanted|{r['tick']for r in signals['changes']})
    expected={r['tick']:r for r in expand_signals(signals['changes'],ticks)if r['tick']in wanted}
    io.require([expected[t]for t in plan['ticks']]==plan['expected'],'Plan differs from original neutral signals')
    io.require(pin_demo(native['demo']['path'])==native['demo']==construction['candidate'],'Exact constructed native candidate required')
    io.require(native['fixed_frame_time']==plan['fixed_frame_time']and
        native['observer_preroll_ticks']==plan['observer_preroll_ticks']and native['exact_seek']is True,
        'Predeclared observation settings required')
    current=samples(native);previous=samples(old);pawn=signals['actor']['pawn'];wire=signals['actor']['pawn_wire']
    io.require(build_plan['actor']['index']==pawn and build_plan['actor']['wire']==wire,
               'Constructed source pawn generation differs')
    io.require(set(current)=={(pawn,wire,t,plan['observer_mode'])for t in wanted},'Complete exact native schedule required')
    for name in ('task_context_source','task_wire_state_source','task_pose_cache_source'):
        io.require(native.get(name+'_unchanged')is True and io.pin(native[name]['path'])==native[name],
                   'Unchanged native reader helper required')
    tools=Toolset();query=a.out.with_suffix('.query.json');queries=[]
    for (_,_,tick,_),(s,x)in current.items():
        length=x['task_wire_state']['dynamic_header_u32'][0]
        io.require(0<length<=512,'Bounded native dynamic vector required')
        queries.append(dict(tick=tick,entity_id=pawn,class_id=build_plan['actor']['class_id'],serial=wire>>14,
            field_paths=[[9,35],[9,33],[9,34]]+[[9,33,i]for i in range(length)]))
    query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
    blob=subprocess.check_output([str(tools.tool('audit-entity-fields')),native['demo']['path'],str(query)],timeout=120)
    io.require(len(blob)<2*1024**2,'Bounded resident query required');resident=collections.defaultdict(dict)
    for row in json.loads(blob):resident[row['tick']][tuple(row['field_path'])]=row['value']
    rows=[];failures=[];parity=[]
    for key,(s,x)in sorted(current.items()):
        tick=key[2];e=expected[tick];w=x['task_wire_state'];c=x['task_serialization_context'];cache=x['task_pose_cache']
        found=resident[tick];length=int(found[9,33][4:-1]);payload=bytes(int(found[9,33,i][4:-1])for i in range(length))
        item=e['weapon']['m_iItemDefinitionIndex'];identity=x['native_weapon_identity']['values']
        cache_poses=[p for g in cache['groups']if g['cache_id']==0 for p in g['poses']if p.get('primary_skeleton')]
        checks=dict(source_health=x['health']==e['pawn']['m_iHealth'],
            source_handle=x['active_weapon_wire_handle']==e['handle'],
            source_item=identity['m_iItemDefinitionIndex']==item,
            source_subclass=identity['m_nSubclassID']==e['weapon']['m_nSubclassID'],
            source_model=item in MODELS and x['weapon']['model_name']==MODELS[item],
            weapon_parent=x['weapon']['parent_scene']==x['pawn']['scene']and x['weapon']['parent_attachment']>=0,
            native_vector=w['two_pass_equal']and w['version']==65538 and found[9,35]=='I32(65538)'and
                w['candidate_dynamic_data_hex']==payload.hex(),
            native_context=c['two_pass_equal']and c['recipe_version']==65538 and c['resource_index_bits']==10 and
                c['resource_vector_candidate']['count']==976 and c['mask_index_bits']==4 and c['mask_vector_candidate']['count']==12,
            cache=cache['two_pass_equal']and cache['cache_zero_present']and len(cache_poses)==1 and
                cache_poses[0]['bone_count']==75 and cache_poses[0]['local_equals_reference']is False,
            finite_physical_poses=all(p['bone_count']==len(p['records'])and p['bone_count']>0 and
                all(len(r)==8 and all(math.isfinite(v)for v in r)for r in p['records'])for p in (x['pawn'],x['weapon'])))
        rows.append(dict(tick=tick,item=item,checks=checks,physical_bones=x['pawn']['bone_count'],
            weapon_model=x['weapon']['model_name'],native_payload_bytes=length,slot=found[9,34],
            primary_cached_bones=cache_poses[0]['bone_count']if cache_poses else None))
        failures.extend(dict(tick=tick,check=k)for k,v in checks.items()if not v)
        if key in previous and tick<1874:
            _,y=previous[key]
            for role in ('pawn','weapon'):
                parity.append(dict(tick=tick,role=role,**pose_errors(x[role],y[role],x['pawn'],y['pawn'])))
    tools.check_unchanged();io.require(pin_demo(native['demo']['path'])==native['demo'],'Candidate changed during audit')
    qr=io.pin(query);io.ordinary_path(query,(io.SCRATCH,))
    subprocess.run(['powershell.exe','-NoProfile','-Command',
        "$ErrorActionPreference='Stop'; $p=$env:BODY_NATIVE_QUERY; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop"],
        env={**os.environ,'BODY_NATIVE_QUERY':str(query)},check=True,capture_output=True)
    report=dict(schema='full-living-body-native-audit.v1',producer=io.pin(__file__),plan=pr,construction=cr,
        native=nr,prefix_native=old_ref,source_signals=sr,rows=rows,failures=failures,passed=not failures,
        prefix_overlap_pose_comparisons=parity,retired_query=qr,frames_saved=0,
        limitations='One living pawn; cached poses and source identity only. Outgoing FP gap at2739, original pose accuracy, all-pawn/death lifecycle, continuous action seams and actual renderer submission remain unqualified. Prefix comparison capture producer changed; it is cross-candidate agreement, not same-input repeatability.',
        conversion_qualified=False,promoted=False)
    a.out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(samples=len(rows),failures=failures,passed=not failures,prefix_comparisons=parity)))
    return 1 if failures else 0


if __name__=='__main__':raise SystemExit(main())

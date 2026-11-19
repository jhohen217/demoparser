"""Exact original-source/cache sampling with a separate setter-compatible check.

This does not reproduce the setter's prior state or qualify physical XYZ. Its
XY check uses only the guaranteed absolute floor read from the native helper,
not a fitted epsilon, the unknown relative scale or an expanded pose envelope.
"""
import json
import math
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .audit_sampled_root_motion_v1 import catalog,checked_rows
from .audit_sampled_planar_motion_v1 import checked_domains
from .native_qangle_blend_2000947_v1 import f32
from .port.port_client_static import Image,cfg,row


def qualify_setter():
    pr,profile=io.document(Path(__file__).parent/'profiles/scene_transform_history_2000947_v1.json')
    client=profile['client'];image=Image(Path(client['path']),client['sha256'])
    apply,=[f for f in profile['functions']if f['name']=='apply_interpolated_transform']
    for instruction in apply['instructions']:
        code=bytes.fromhex(instruction['bytes'])
        io.require(image.read(int(instruction['rva'],16),len(code))==code,'Native origin apply code changed')
    witnesses={int(i['rva'],16):(i['mnemonic'],i['operands'])for i in apply['instructions']}
    expected={0xa1b68b:('movss','xmm0, dword ptr [rdi + 0xe4]'),
        0xa1b6bf:('call','0x1809f5ce0'),0xa1b6cc:('test','al, al'),
        0xa1b6ce:('jne','0x180a1b6f6'),0xa1b6e5:('movsd','qword ptr [rdi + 0xe4], xmm0'),
        0xa1b6ed:('movss','dword ptr [rdi + 0xec], xmm8')}
    io.require(all(witnesses[k]==v for k,v in expected.items()),'Origin near-equality must actually guard writes')
    functions=[]
    for name,entry in (('origin_vector_near_equal',0x9f5ce0),('relative_absolute_scalar_near_equal',0x9dea70),('coordinate_scale_import',0x35dca0)):
        instructions,external=cfg(image,entry)
        # Retain each closed helper body and verify its pivotal operations.
        io.require(not external and instructions[0].address-image.base==entry,'Whole installed helper required')
        functions.append(dict(name=name,entry=entry,instructions=[row(image,i)for i in instructions]))
    instructions={int(i['rva'],16):(i['mnemonic'],i['operands'])for f in functions for i in f['instructions']}
    expected={0x9f5cf5:('call','0x18035dca0'),0x9f5cfa:('movss','xmm6, dword ptr [rip + 0x120eeca]'),
        0x9f5d09:('divss','xmm2, xmm0'),0x9f5d11:('movaps','xmm3, xmm6'),
        0x9f5d22:('movaps','xmm3, xmm6'),0x9f5d38:('movaps','xmm3, xmm6'),
        0x9dea7b:('subss','xmm5, xmm1'),0x9dea85:('maxss','xmm0, xmm1'),
        0x9dea8c:('mulss','xmm0, xmm2'),0x9dea90:('maxss','xmm3, xmm0'),
        0x9dea94:('comiss','xmm3, xmm5'),0x9dea97:('setae','al')}
    io.require(all(instructions[k]==v for k,v in expected.items()),'Bound native absolute/relative comparison required')
    epsilon=struct.unpack('<f',image.read(0x1c04bcc,4))[0]
    io.require(epsilon==1/256,'Installed absolute origin comparison floor changed')
    return dict(profile=pr,client=client,functions=functions,absolute_floor=epsilon,constant_rva='0x1c04bcc',
        apply_callback=apply['entry'],apply_instruction_bytes_checked=len(apply['instructions']),
        rule='abs(f32(a-b)) <= max(1/256, max(abs(a),abs(b)) * (1/256 / g_flConfigMaxCoord))',
        observed_compatibility_uses_only_absolute_floor=True,imported_relative_scale_value_used=False,
        actual_setter_prior_state_replayed=False,physical_xyz_qualified=False)


def compatible_xy(source,physical,epsilon):
    io.require(len(source)==len(physical)==3 and epsilon==1/256,'Exact native floor and XYZ vectors required')
    io.require(all(math.isfinite(x)for x in source+physical),'Finite source and observed physical positions required')
    return all(abs(f32(a-b))<=epsilon for a,b in zip(source[:2],physical[:2]))


def audit_loaded(audit_ref,audit,native,phase_ref,prefix,tools,channel):
    io.require(prefix.is_absolute()and prefix.is_relative_to(io.SCRATCH),'Dockcase setter motion audit required')
    path=Path(str(prefix)+'.json');io.require(not path.exists(),'Fresh setter motion audit required');io.ordinary_path(path.parent,(io.SCRATCH,))
    values,proof=catalog(audit,native,prefix,tools);rows,counts,xyz_refusals=checked_rows(audit,native,values)
    channel_refusals,planar_refusals,residuals=checked_domains(rows,audit['rows'],xyz_refusals)
    epsilon=channel['origin_setter']['absolute_floor'];incompatible=[]
    for predicted,raw in zip(rows,audit['rows'],strict=True):
        ok=compatible_xy(predicted['position'],raw['pawn_root'],epsilon)
        predicted['physical_xy_native_absolute_floor_compatible']=ok
        if not ok:incompatible.append(dict(label=predicted['label'],client_frame=predicted['client_frame'],source=predicted['position'],physical=raw['pawn_root']))
    counts.update(applied_planar_checks=len(rows),applied_planar_exact=len(rows)-len(planar_refusals),
        physical_xyz_mismatches=len(residuals),physical_xy_absolute_floor_compatible=len(rows)-len(incompatible))
    tools.check_unchanged();io.require(pin_demo(audit['source']['path'])==audit['source'],'Original source changed')
    result=dict(schema='source-sampled-setter-compatible-motion-audit.v1',producer=io.pin(__file__),
        source_audit_producer=io.pin(Path(__file__).with_name('audit_sampled_root_motion_v1.py')),
        domain_audit_producer=io.pin(Path(__file__).with_name('audit_sampled_planar_motion_v1.py')),
        sampler_producer=io.pin(Path(__file__).with_name('source_scene_origin_v1.py')),motion=audit_ref,phase=phase_ref,
        observation=audit['observation'],source=audit['source'],candidate=audit['candidate'],channel=channel,catalog=values,
        catalog_proof=proof,tools=tools.receipt(),rows=rows,counts=counts,source_channel_refusals=channel_refusals,
        applied_planar_exact_refusals=planar_refusals,applied_xy_native_floor_incompatible=incompatible,physical_xyz_mismatches=residuals,
        source_origin_channel_qualified=not channel_refusals,source_motion_conditioning_qualified=not channel_refusals and not incompatible,
        source_planar_motion_qualified=not channel_refusals and not planar_refusals,full_applied_physical_root_xyz_qualified=not xyz_refusals,
        actual_setter_prior_state_replayed=False,physical_z_offsets_fitted_or_subtracted=False,all_rows_retained=True,
        native_positions_used_as_input=False,pose_limits_changed=False,conversion_qualified=False,promoted=False)
    with path.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    return io.pin(path),result

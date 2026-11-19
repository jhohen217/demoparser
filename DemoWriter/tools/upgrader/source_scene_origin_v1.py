"""Original source-cell origins at the independently observed scene sampler.

Native positions are verification only. The source catalog and existing bound
sampler endpoints/fraction supply every predicted value. No label offset,
coordinate fit, measured bone value or translation tolerance is an input.
"""
import math
import struct
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_qangle_blend_2000947_v1 import f32

FIELDS=tuple('m_'+part+axis for part in ('cell','vec')for axis in 'XYZ')


def origin(fields):
    io.require(set(FIELDS)<=fields.keys(),'All recorded origin-cell components required')
    result=[]
    for axis in 'XYZ':
        cell,offset=fields['m_cell'+axis],fields['m_vec'+axis]
        io.require(type(cell)is int and 0<=cell<=65535 and type(offset)in(int,float)and math.isfinite(offset),
                   'Finite typed source origin components required')
        result.append(f32(f32(cell*512-16384)+f32(offset)))
    return result


def sample(phase,catalog):
    prediction=phase['scene_sampler'];source=phase['source_scene_sample']
    io.require(not source['native_scene_angles_used_as_input']and not source['measured_bones_used_as_input']
        and not phase['measured_bones_used_for_source_aim'],'No native geometry may supply source positions')
    io.require(source['original_source_ticks']==prediction['endpoints']and source['branch']==prediction['branch'],
               'Same actual independent scene source endpoints/branch required')
    values=[origin(catalog[str(label)]['fields'])for label in source['original_source_labels']]
    kind=prediction['classification']
    if kind=='native_scene_rotation_blend':
        t=prediction['alpha'];io.require(len(values)==2 and 0<t<1,'Bound original source bracket/fraction required')
        result=[f32(a+f32(f32(b-a)*f32(t)))for a,b in zip(*values)]
    else:
        io.require(kind in('exact_scene_rotation_endpoint','native_secondary_newest_reset_candidate')and len(values)==1,
                   'One exact or secondary newest source position required')
        result=values[0]
    return dict(position=result,position_hex=struct.pack('<3f',*result).hex(),source_labels=source['original_source_labels'],
        source_ticks=source['original_source_ticks'],branch=prediction['branch'],
        fraction=prediction.get('alpha'),native_positions_used_as_input=False)


def motion(before,after,source_before,source_after,interval):
    elapsed=(after['observed_time']-before['observed_time'])/interval
    io.require(interval==1/64 and math.isfinite(elapsed)and elapsed>0,'Actual positive observed source-sampler interval required')
    delta=[b-a for a,b in zip(source_before['position'],source_after['position'])]
    planar=math.hypot(*delta[:2]);heading=math.degrees(math.atan2(delta[1],delta[0]))
    yaw=after['source_scene_sample']['angles'][1]
    return dict(planar_step_per_server_tick=planar/elapsed,world_step_per_server_tick=math.sqrt(sum(x*x for x in delta))/elapsed,
        movement_relative_body_degrees=(heading-yaw+180)%360-180 if planar>.001 else None,
        origin=source_after['position'],previous_origin=source_before['position'],elapsed_nominal_ticks=elapsed,
        units='Source scene-channel displacement per nominal1/64s of observed time; not graph generation time',
        native_positions_used_as_input=False)


def qualify_linear_channel():
    profile_ref,profile=io.document(Path(__file__).parent/'profiles/scene_transform_history_2000947_v2.json')
    client=profile['client'];io.require(io.pin(client['path'])==client,'Installed scene interpolation binary changed')
    raw=Path(client['path']).read_bytes();pe=struct.unpack_from('<I',raw,0x3c)[0]
    io.require(raw[pe:pe+4]==b'PE\0\0','Installed PE image required')
    count=struct.unpack_from('<H',raw,pe+6)[0];size=struct.unpack_from('<H',raw,pe+20)[0];sections=pe+24+size
    def at(rva,n):
        matches=[]
        for i in range(count):
            start=sections+i*40;virtual,va,length,offset=struct.unpack_from('<IIII',raw,start+8)
            if va<=rva and rva+n<=va+length:matches.append(raw[offset+rva-va:offset+rva-va+n])
        io.require(len(matches)==1 and len(matches[0])==n,'Unique complete installed code span required');return matches[0]
    function,=profile['functions']
    io.require(function['entry']==0x17446a0,'Bound full CTransform interpolation helper required')
    for instruction in function['instructions']:
        code=bytes.fromhex(instruction['bytes']);io.require(at(int(instruction['rva'],16),len(code))==code,'Position helper code witness changed')
    needed={0x17446c7:('movaps','xmm8, xmm3'),0x1744770:('movaps','xmm2, xmm8'),
        0x174478d:('shufps','xmm2, xmm2, 0'),0x17447b8:('movups','xmm1, xmmword ptr [rdx]'),
        0x17447bb:('movups','xmm0, xmmword ptr [r8]'),0x17447bf:('subps','xmm0, xmm1'),
        0x17447cb:('mulps','xmm2, xmm0'),0x17447ce:('addps','xmm1, xmm2'),
        0x17447d1:('movups','xmmword ptr [rcx], xmm1')}
    actual={int(i['rva'],16):(i['mnemonic'],i['operands'])for i in function['instructions']}
    io.require(all(actual[k]==v for k,v in needed.items()),'Original alpha and exact subtract/multiply/add position channel required')
    return dict(profile=profile_ref,client=client,all_helper_instruction_bytes_checked=len(function['instructions']),
        position_instruction_rvas=[hex(x)for x in needed],position_rule='f32(old + f32(f32(new-old)*original_f32_alpha))',
        native_dynamic_channel_qualified=False,parents_or_setter_hysteresis_reimplemented=False)

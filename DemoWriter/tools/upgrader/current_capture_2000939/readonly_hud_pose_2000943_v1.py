"""Paired cached geometry for actual HUD models; no renderer-pass claim."""
import math
import struct
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number, pointer, resolve
from ..readonly_pose_metrics_v1 import angle
from .readonly_scene_owner_2000943_v1 import scene_owner
from .readonly_pose_2000943_v1 import CHUNKS
from .readonly_hud_links_2000943_v1 import hud_links


ARM_JOINTS = frozenset(n+'_'+s for n in ('clavicle','arm_upper','arm_lower','hand') for s in ('L','R'))


def pose_difference(a, b):
    common=sorted(set(a['names']) & set(b['names']))
    io.require(common,'Compared models have no common bones')
    rows=[]
    for name in common:
        x=a['records'][a['names'].index(name)];y=b['records'][b['names'].index(name)]
        rows.append(dict(name=name,distance=math.dist(x[:3],y[:3]),angle_degrees=angle(x[4:8],y[4:8])))
    joints=[r for r in rows if r['name'] in ARM_JOINTS]
    return dict(same_array=a['array']==b['array'],same_model_object=a['model_object']==b['model_object'],
                same_bone_order=a['bone_order_sha256']==b['bone_order_sha256'],
                records_equal=a['records']==b['records'],common_bones=len(common),
                max_distance=max(r['distance'] for r in rows),max_angle_degrees=max(r['angle_degrees'] for r in rows),
                arm_joints=joints,all_bones=rows)


def hud_pose_links(reader, actor, inventory):
    links=hud_links(reader,actor,strict=False)
    models={role:reader.object_pose(actor[role+'_entity']) for role in ('pawn','weapon')}
    identities={role:scene_owner(reader,actor[role+'_entity']) for role in ('pawn','weapon')}
    allowed={pointer(reader,models[role]['scene']) for role in ('pawn','weapon')}
    children=reader.scene_children(models['pawn']['scene'],allowed)
    arms=[r for r in inventory['rows'] if r.get('pawn_index')==actor['index'] and
          r.get('owner_identity',{}).get('rtti',{}).get('type_name')=='.?AVC_CS2HudModelArms@@']
    weapons=[r for r in children if r.get('owner_identity',{}).get('rtti',{}).get('type_name')=='.?AVC_CS2HudModelWeapon@@']
    selections={}
    for role,candidates in (('hud_arms',arms),('hud_weapon',weapons)):
        explicit=links['models'].get(role)
        matches=[r for r in candidates if (r['owner_entity']==explicit['entity'] if explicit else
                 (role=='hud_arms' or r.get('model_name')==models['weapon']['model_name']))]
        io.require(len(matches)==1,'One unambiguous HUD model in the selected pawn tree required: '+role)
        row=matches[0];models[role]=reader.object_pose(row['owner_entity']);identities[role]=row['owner_identity']
        io.require(scene_owner(reader,row['owner_entity'])==identities[role],'HUD model lifetime changed')
        selections[role]='explicit_full_handle' if explicit else 'unique_typed_pawn_tree_model'
    io.require(models['hud_weapon']['model_name']==models['weapon']['model_name'],'Explicit HUD active resource differs')
    io.require(models['hud_weapon']['parent_scene'] in (models['hud_arms']['scene'],models['pawn']['scene'],models['weapon']['scene']),
               'Explicit HUD weapon has an unexpected scene parent')
    io.require(any(r['owner_entity']==models['hud_weapon']['entity'] for r in weapons),
               'Explicit HUD weapon is absent from the selected pawn scene tree')

    def take():
        bound=reader.bound_actor(actor['index'],actor['source_wire_handle'])
        io.require(all(bound[k]==actor[k] for k in ('pawn_full_handle','active_weapon_full_handle','pawn_entity','weapon_entity')),
                   'HUD probe actor/active-weapon lifetime changed')
        chunks=pointer(reader,reader.client+CHUNKS);poses={}
        for role,prior in models.items():
            ident=identities[role];entity=prior['entity'];scene=prior['scene'];count=prior['bone_count']
            io.require(resolve(reader,chunks,ident['full_handle'])==(entity,ident['record']) and
                       pointer(reader,entity)==reader.client+int(ident['rtti']['vtable_rva'],16),
                       'HUD probe entity generation/class changed')
            io.require(pointer(reader,entity+0x330)==scene and pointer(reader,scene+0x30)==entity and
                       pointer(reader,scene+0x1e0)==prior['model_binding'] and
                       pointer(reader,prior['model_binding'])==prior['model_object'] and
                       number(reader,prior['model_object']+0x178,'i')==count and
                       number(reader,scene+0x1d4,'H')==count,'HUD probe model identity/count changed')
            array=pointer(reader,scene+0x1c0);raw=read(reader,array,count*32)
            records=[list(struct.unpack_from('<8f',raw,i*32)) for i in range(count)]
            io.require(all(math.isfinite(v) for r in records for v in r) and
                       all(.8<=sum(v*v for v in r[4:8])<=1.2 for r in records),'Invalid HUD pose records')
            io.require(pointer(reader,scene+0x1c0)==array,'HUD probe array changed')
            poses[role]=dict(prior,array=array,records=records,
                scene_origin=list(struct.unpack('<3f',read(reader,scene+0xc8,12))),
                parent_scene=number(reader,scene+0x38,'Q'),parent_attachment=number(reader,scene+0x100,'h'))
        io.require(poses['hud_weapon']['parent_scene']==models['hud_weapon']['parent_scene'],
                   'HUD weapon parent changed')
        for row in links['raw_handles']:
            io.require(number(reader,row['source_entity']+row['offset'],'I')==row['full_handle'],
                       'Explicit HUD handle changed during pose reads')
        io.require(number(reader,models['hud_arms']['entity']+0x520,'I')==actor['pawn_full_handle'],
                   'HUD arm owner changed')
        return poses

    for attempt in range(40):
        before=reader.clock();first=take();second=take();after=reader.clock()
        if first==second and all(before[k]==after[k] for k in ('pointer','frame_candidate','tick_candidate')):break
        if attempt==39:raise ValueError('HUD pose/frame did not settle across paired reads')
        time.sleep(.003)
    arm=first['hud_arms'];weapon=first['hud_weapon']
    io.require('wpn' in arm['names'],'HUD arm weapon anchor missing')
    anchor=arm['records'][arm['names'].index('wpn')];root=weapon['records'][0]
    return dict(producer=io.pin(__file__),two_pass_equal=True,attempts=attempt+1,before_clock=before,after_clock=after,
        hud_weapon_candidates=len(weapons),selection=selections,
        hud_weapon_parent_role=next(role for role in ('hud_arms','pawn','weapon') if
                                   models[role]['scene']==models['hud_weapon']['parent_scene']),
        hud_handle_links=links,
        identities=identities,poses=first,
        pawn_to_hud_arms=pose_difference(first['pawn'],arm),
        server_weapon_to_hud_weapon=pose_difference(first['weapon'],weapon),
        hud_weapon_to_arm_wpn=dict(distance=math.dist(anchor[:3],root[:3]),angle_degrees=angle(anchor[4:8],root[4:8])),
        renderer_submission_qualified=False,coordinate_space_qualified=False)

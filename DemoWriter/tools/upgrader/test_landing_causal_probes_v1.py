"""Regression against two retained native-bound C5 task vectors, not a builder mirror."""
import copy
import math
import struct
import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_landing_causal_probes_v1 import hold,aim_fields,base_weight,IDLE
from .compare_landing_causal_snapshots_v1 import unique_snapshots,model_positions,differences
from .audit_landing_transition_assets_v1 import linear_weights
from .audit_sampled_motion_conditioning_v1 import sampled_fact


# Retained c5-remaining-sampled-task-inputs-2000947-v1.json:
# B61BF02C2ED3819BA6F3F93F45E5A588681DE9EB00AF9281E8E83D2D30BE7A22.
# Exact resident payload/slot observations, not synthetic task-encoder output.
VECTORS={
    434:('9543382084234608a798700e3a248570160ba7b9a35e403006256740b43a5b2e',
         '8d17020093fcffd3f2ffaf60a4ffff47932c52d2b248a960a445ca47a15e5f48386d21c1123c0b096e3e3d0700f03f00ae0340fb1f00b68a32fc632f5d3b04fb0780df0378dd0306'),
    435:('5543382084700639a284700e0a27a9635640ac05e55e40303a5926',
         '8e17020023fdff4ff2ff7f672487d1491c46efa479fdade1b4b7865ff0bc35387af71c00c0ff00b80e80ed7f00d83a2ff1aff673cfb0ed1fe07d0f40740f18'),
}


def row(label):
    top,payload=VECTORS[label];context=dict(resource_count=976,resource_index_bits=10,mask_count=12,mask_index_bits=4,recipe_version=65538)
    recipe=decode(bytes.fromhex(top),bytes.fromhex(payload),context)
    fields={f['name']:f['raw']for f in recipe['payload']['fields']}
    return dict(label=label,version=65538,topology_hex=top,payload_hex=payload,context=context,tasks=recipe['tasks'],
        decoded_stream=recipe['payload'],samples=[dict(index=t['index'],clip=IDLE if fields[f"task{t['index']}.sample.resource_index"]==463 else'other')
                                                for t in recipe['tasks']if t['type_id']==1])


class LandingCausalTests(unittest.TestCase):
    def test_native_aim_hold_keeps_header_and_all_complementary_bits(self):
        primary,previous=row(435),row(434);saved=copy.deepcopy(primary)
        payload,changes=hold(primary,previous,'aim_hold')
        target=decode(bytes.fromhex(primary['topology_hex']),payload,primary['context'])
        a={f['name']:f['raw']for f in primary['decoded_stream']['fields']};b={f['name']:f['raw']for f in target['payload']['fields']}
        self.assertEqual(primary,saved);self.assertEqual(len(changes),5)
        self.assertEqual(b['header'],137102)
        self.assertEqual(b['task19.aim.member74.raw16'],42476)
        self.assertEqual(b['task19.aim.member78.raw16'],34667)
        self.assertTrue(all(a[k]==b[k]for k in a if'.aim.'not in k))
        self.assertEqual(target['payload']['opaque_tail_raw'],primary['decoded_stream']['opaque_tail_raw'])

    def test_landing_hold_changes_only_the_native_base_blend(self):
        primary,previous=row(435),row(434)
        self.assertEqual(base_weight(previous)['name'],'task16.blend.weight_raw8')
        self.assertEqual(base_weight(primary)['name'],'task12.blend.weight_raw8')
        payload,changes=hold(primary,previous,'landing_blend_hold')
        target=decode(bytes.fromhex(primary['topology_hex']),payload,primary['context'])
        self.assertEqual(changes,[dict(name='task12.blend.weight_raw8',offset=next(f['offset']for f in primary['decoded_stream']['fields']if f['name']=='task12.blend.weight_raw8'),width=8,before=239,after=159)])
        old=aim_fields(primary);new={f['name']:f['raw']for f in target['payload']['fields']}
        self.assertTrue(all(new[f['name']]==f['raw']for f in old.values()))

    def test_wrong_packet_version_unknown_mode_and_ambiguous_idle_refuse(self):
        for mutation in ('label','version','mode','idle'):
            primary,previous=row(435),row(434);mode='landing_blend_hold'
            if mutation=='label':previous['label']=433
            elif mutation=='version':primary['version']=2
            elif mutation=='mode':mode='invented'
            else:primary['samples']=[]
            with self.assertRaises(ValueError):hold(primary,previous,mode)

    def test_primary_history_duplicates_agree_or_refuse_without_selection(self):
        records=[(100,b'a'),(100,b'a'),(101,b'b')]
        self.assertEqual(unique_snapshots(records,[100,101]),{100:b'a',101:b'b'})
        with self.assertRaises(ValueError):unique_snapshots(records,[102])
        with self.assertRaises(ValueError):unique_snapshots([*records,(100,b'other')],[100])

    def test_fk_removes_world_translation_rotation_and_keeps_parent_scale(self):
        names=['root_motion','pelvis','ankle_R'];parents=[-1,0,1]
        root=(0,0,0,2,0,0,0,1);pelvis=(1,0,0,1,0,0,0,1);ankle=(0,3,0,1,0,0,0,1)
        def blob(rows):return b''.join(struct.pack('<8f',*r)for r in rows)
        before=model_positions(blob([root,pelvis,ankle]),names,parents)
        q=math.sqrt(.5);turned=(10,20,30,2,0,0,q,q)
        after=model_positions(blob([turned,pelvis,ankle]),names,parents)
        self.assertEqual(before['ankle_R'],[2.,6.,0.])
        self.assertTrue(all(abs(a-b)<1e-12 for a,b in zip(before['ankle_R'],after['ankle_R'])))
        negated=blob([root,pelvis,(*ankle[:4],0,0,0,-1)])
        result=differences(blob([root,pelvis,ankle]),negated,names)
        self.assertEqual(result[0]['bone'],'ankle_R');self.assertEqual(result[0]['rotation_error_degrees'],0)

    def test_asset_duration_alternatives_do_not_justify_a_frozen_weight(self):
        elapsed=[1/64,2/64,3/64,4/64]
        self.assertEqual(linear_weights(.05000000074505806,elapsed),[80,159,239,255])
        self.assertEqual(linear_weights(.20000000298023224,elapsed),[20,40,60,80])
        with self.assertRaises(ValueError):linear_weights(0,elapsed)

    def test_sampled_motion_uses_the_observed_endpoint_not_a_fixed_label_shift(self):
        phase=dict(body_sampler=dict(classification='exact_history_endpoint',endpoints=[137102]),
                   source_scene_sample=dict(original_source_labels=[435],original_source_ticks=[137102],native_scene_angles_used_as_input=False),
                   measured_bones_used_for_source_aim=False)
        facts={435:dict(source_motion={},source_kinematics=dict(movement_relative_body_degrees=-131.176987))}
        value,refusal=sampled_fact(phase,facts);self.assertIsNone(refusal);self.assertEqual(value['source_label'],435)
        phase['body_sampler']['classification']='native_two_snapshot_blend'
        self.assertIsNone(sampled_fact(phase,facts)[0])
        phase['body_sampler']['classification']='exact_history_endpoint';phase['source_scene_sample']['original_source_ticks']=[137103]
        self.assertEqual(sampled_fact(phase,facts)[1],'body_and_scene_source_endpoints_differ')


if __name__=='__main__':unittest.main()

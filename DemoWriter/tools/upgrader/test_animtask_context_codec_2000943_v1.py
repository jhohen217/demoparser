import copy
import unittest

from .animtask_context_codec_2000943_v1 import decode,encode_fields

# Source-pinned AK rows: public conversion pawn302/1773 and genuine421/1767.
# Context widths are observed from current owned client memory, not fitted.
CONVERTED=('d421841382604208c7ee142a4aa76501',
    'c81c0200490000f00500f01c000085ff03001051440040701d00c17500042850e41c00806876d77104102000407a00')
GENUINE=('b421841382604238658ace6149',
    '6f070000820200300a00c0e6000028fc1f00808822560004f700204091730000221400c01140f90000c03d808626000000000000000000000000000000000000')
OLD=dict(recipe_version=2,resource_index_bits=10,mask_index_bits=4,resource_count=976,mask_count=12)
NEW=dict(recipe_version=65539,resource_index_bits=11,mask_index_bits=4,resource_count=1041,mask_count=12)
HYBRID=(CONVERTED[0],
    'c81c0200490000f00500f01c000085ff03001051440040701d00c17500042850e41c00806876d77104503e00407a0fa0a10900')
HYBRID_CONTEXT=dict(OLD,recipe_version=65538)
C4_IDLE=('a401403821010d0554e6ae20',
    'f6050000825a6c0804050040c1280000ff03601eaf1dff0306007004f01f0000b00900a00910260080264000a826000000000000000000000000000000000000')


def fixture(pair,context):return decode(*(bytes.fromhex(s)for s in pair),context)


class TaskContextCodecTests(unittest.TestCase):
    def test_native_c4_idle_cached_write_has_six_bits_before_following_sampler(self):
        d=fixture(C4_IDLE,NEW);cache=next(t for t in d['tasks']if t['type_id']==0)
        self.assertEqual((cache['dependencies'],cache['payload_start'],cache['payload_end']),([0],59,65))
        fields={f['name']:f['raw']for f in d['payload']['fields']}
        self.assertEqual(fields['task1.cached_pose.cache_id_raw6'],1)
        self.assertEqual(fields['task2.sample.resource_index'],642)
        self.assertEqual((fields['task8.aim.member97.raw3'],fields['task8.aim.member98.raw5']),(5,9))
        self.assertEqual(d['payload']['consumed_bits'],302)
        self.assertEqual(encode_fields(d['payload']).hex(),C4_IDLE[1])
        p=copy.deepcopy(d['payload']);next(f for f in p['fields']if f['name']=='task1.cached_pose.cache_id_raw6')['raw']=63
        changed=encode_fields(p);old=bytes.fromhex(C4_IDLE[1])
        self.assertEqual([(i,a^b)for i,(a,b)in enumerate(zip(old,changed))if a!=b],[(7,240),(8,1)])

    def test_registered_foot_ik_is_still_refused_without_its_full_payload_layout(self):
        with self.assertRaisesRegex(ValueError,'Unsupported task class: 15'):
            decode(bytes.fromhex('f101'),bytes(4),NEW)

    def test_native_admitted_low2_high1_keeps_old_resource_indices(self):
        old=fixture(CONVERTED,OLD);hybrid=fixture(HYBRID,HYBRID_CONTEXT)
        self.assertEqual(hybrid['context']['recipe_version'],65538)
        self.assertEqual(hybrid['payload']['consumed_bits'],406)
        self.assertEqual(hybrid['payload']['opaque_tail_bits'],2)
        for suffix in ('sample.resource_index','sample.normalized_time_raw16'):
            values=lambda d:[f['raw']for f in d['payload']['fields']if f['name'].endswith(suffix)]
            self.assertEqual(values(old),values(hybrid))
        aim={f['name'].split('.aim.',1)[1]:f['raw']for f in hybrid['payload']['fields']if '.aim.'in f['name']}
        self.assertEqual((aim['member95.raw3'],aim['member96.raw5'],aim['member90.raw8']),(5,9,13))
        self.assertEqual(encode_fields(hybrid['payload']).hex(),HYBRID[1])
        self.assertFalse(hybrid['conversion_qualified'])

    def test_both_native_scoped_streams_reconstruct_every_byte(self):
        for pair,context,end,tail in((CONVERTED,OLD,375,1),(GENUINE,NEW,376,136)):
            with self.subTest(version=context['recipe_version']):
                d=fixture(pair,context)
                self.assertEqual(encode_fields(d['topology']).hex(),pair[0])
                self.assertEqual(encode_fields(d['payload']).hex(),pair[1])
                self.assertEqual(d['payload']['consumed_bits'],end)
                self.assertEqual(d['payload']['opaque_tail_bits'],tail)
                self.assertFalse(d['opaque_tail_semantics_qualified'])

    def test_current_aim_version_reads31_extra_bits_before_snap(self):
        d=fixture(GENUINE,NEW);aim=next(t for t in d['tasks']if t['type_id']==14)
        self.assertEqual(aim['payload_end']-aim['payload_start'],103)
        values={f['name'].split('.',1)[1]:f['raw']for f in d['payload']['fields']if f['name'].startswith('task9.')}
        self.assertEqual(values['aim.member90.raw8'],13)
        self.assertEqual(values['aim.member95.raw3'],5)
        self.assertEqual(values['aim.member96.raw5'],9)
        self.assertEqual(d['tasks'][-1]['payload_start'],374)
        old=fixture(CONVERTED,OLD);aim=next(t for t in old['tasks']if t['type_id']==14)
        self.assertEqual(aim['payload_end']-aim['payload_start'],72)

    def test_wrong_context_refused_instead_of_searching_for_a_fit(self):
        context=dict(NEW,resource_index_bits=10)
        with self.assertRaises(ValueError):fixture(GENUINE,context)

    def test_nonzero_opaque_suffix_and_padding_are_preserved(self):
        payload=bytes.fromhex(GENUINE[1]);changed=payload[:-17]+bytes(range(1,18))
        d=decode(bytes.fromhex(GENUINE[0]),changed,NEW)
        self.assertEqual(encode_fields(d['payload']),changed)
        payload=bytearray.fromhex(CONVERTED[1]);payload[-1]|=0x80
        d=decode(bytes.fromhex(CONVERTED[0]),bytes(payload),OLD)
        self.assertEqual(encode_fields(d['payload']),bytes(payload))

    def test_field_edit_cannot_change_other_bits_or_exceed_width(self):
        d=fixture(CONVERTED,OLD);p=copy.deepcopy(d['payload'])
        field=next(f for f in p['fields']if f['name'].endswith('aim.member98.raw5'))
        self.assertEqual(field['offset'],368);field['raw']=15
        result=encode_fields(p);original=bytes.fromhex(CONVERTED[1])
        self.assertEqual([i for i,(a,b)in enumerate(zip(original,result))if a!=b],[46])
        self.assertEqual(original[46]^result[46],15)
        field['raw']=32
        with self.assertRaises(ValueError):encode_fields(p)

    def test_truncated_payload_or_unknown_context_refused(self):
        with self.assertRaises(ValueError):decode(bytes.fromhex(GENUINE[0]),bytes.fromhex(GENUINE[1])[:44],NEW)
        for context in(dict(NEW,recipe_version=131075),dict(NEW,mask_index_bits=0),dict(NEW,resource_count=100)):
            with self.subTest(context=context),self.assertRaises(ValueError):fixture(GENUINE,context)


if __name__=='__main__':unittest.main()

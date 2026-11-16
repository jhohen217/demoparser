import unittest
from unittest.mock import patch
from types import SimpleNamespace
from . import readonly_weapon_state_2000943_v1 as target


class WeaponStateWitnessTests(unittest.TestCase):
    def setUp(self):
        self.base=0x100000;self.record=self.base+0x100;self.array=self.base+0x200
        self.profile=dict(schema='native-weapon-state-schema.2000943.v1',client=dict(sha256='A'*64),
            class_name='C_CSWeaponBase',class_record_rva='0x100',size=4096,field_count=4,fields=[])
        self.pointers={self.record+8:0x500001,self.record+48:self.array}
        self.strings={0x500001:'C_CSWeaponBase'}
        self.numbers={self.record+32:4096,self.record+36:4}
        for index,name in enumerate(target.FORMATS):
            slot=self.array+index*32;offset=0x10+index*4
            self.profile['fields'].append(dict(name=name,offset=offset,field_record_rva=hex(slot-self.base)))
            self.pointers[slot]=0x500101+index*64;self.strings[self.pointers[slot]]=name
            self.numbers[slot+16]=offset
        self.entity=0x600000;self.actor=dict(index=143,source_wire_handle=123,active_weapon_full_handle=456,weapon_entity=self.entity)
        self.bound=dict(active_weapon_full_handle=456,weapon_entity=self.entity)
        self.reader=SimpleNamespace(client=self.base,modules={'client.dll':dict(sha256='A'*64)},bound_actor=lambda *_:dict(self.bound))
        values=dict(m_iWeaponGameplayAnimState=11,m_flWeaponGameplayAnimStateTimestamp=2.,m_nDeployTick=100,m_flWeaponActionPlaybackRate=1.)
        for field in self.profile['fields']:self.numbers[self.entity+field['offset']]=values[field['name']]
        self.patches=[patch.object(target.io,'document',return_value=(dict(path='witness.json'),self.profile)),
            patch.object(target,'pointer',side_effect=lambda _,address,*args:self.pointers[address]),
            patch.object(target,'string',side_effect=lambda _,address:self.strings[address]),
            patch.object(target,'number',side_effect=lambda _,address,fmt:self.numbers[address])]
        for p in self.patches:p.start();self.addCleanup(p.stop)

    def test_validates_loaded_class_fields_and_reads_paired_values(self):
        result=target.weapon_state(self.reader,self.actor)
        self.assertEqual(result['values']['m_iWeaponGameplayAnimState'],11)
        self.assertTrue(result['two_pass_equal'])

    def test_rejects_schema_offset_mismatch(self):
        self.numbers[self.array+16]=0x20
        with self.assertRaisesRegex(ValueError,'state field differs'):target.weapon_state(self.reader,self.actor)

    def test_rejects_different_module_and_weapon_generation(self):
        self.profile['client']['sha256']='B'*64
        with self.assertRaisesRegex(ValueError,'different client'):target.weapon_state(self.reader,self.actor)
        self.profile['client']['sha256']='A'*64
        self.bound['active_weapon_full_handle']=457
        with self.assertRaisesRegex(ValueError,'lifetime differs'):target.weapon_state(self.reader,self.actor)

    def test_rejects_nonfinite_values_and_midread_identity_change(self):
        self.numbers[self.entity+0x14]=float('inf')
        with self.assertRaisesRegex(ValueError,'Nonfinite'):target.weapon_state(self.reader,self.actor)
        self.numbers[self.entity+0x14]=2.
        calls=iter([self.bound,dict(self.bound,active_weapon_full_handle=457)])
        self.reader.bound_actor=lambda *_:next(calls)
        with self.assertRaisesRegex(ValueError,'changed across paired'):target.weapon_state(self.reader,self.actor)


if __name__=='__main__':unittest.main()

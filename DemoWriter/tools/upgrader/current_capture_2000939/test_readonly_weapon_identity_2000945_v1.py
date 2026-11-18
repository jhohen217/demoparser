from types import SimpleNamespace
import unittest
from unittest.mock import patch
from . import readonly_weapon_identity_2000945_v1 as target


class WeaponIdentityTests(unittest.TestCase):
    def setUp(self):
        self.base=0x100000;self.entity=0x800000;self.pointers={};self.strings={};self.numbers={};classes={}
        fields={'m_nSubclassID':0x10,'m_bAttributesInitialized':0x20,'m_AttributeManager':0x40,'m_Item':0x10,
                'm_iItemDefinitionIndex':0x20,'m_bInitialized':0x24,'m_nFallbackPaintKit':0x200,
                'm_nFallbackSeed':0x204,'m_flFallbackWear':0x208,'m_nFallbackStatTrak':0x20c}
        for i,(name,wanted) in enumerate(target.REQUIRED.items()):
            record=self.base+0x100+i*0x100;array=self.base+0x1000+i*0x100
            name_pointer=0x500000+i*0x100;self.pointers[record+8]=name_pointer;self.strings[name_pointer]=name
            self.pointers[record+48]=array;self.numbers.update({record+32:0x2000,record+36:len(wanted)})
            rows=[]
            for j,name_field in enumerate(sorted(wanted)):
                slot=array+32*j;ptr=0x600000+i*0x1000+j*0x100
                self.pointers[slot]=ptr;self.strings[ptr]=name_field;self.numbers[slot+16]=fields[name_field]
                rows.append(dict(name=name_field,offset=fields[name_field],field_record_rva=hex(slot-self.base)))
            classes[name]=dict(class_record_rva=hex(record-self.base),size=0x2000,field_count=len(rows),fields=rows)
        self.profile=dict(schema='native-weapon-identity-schema.2000945.v1',client=dict(sha256='a'),classes=classes)
        self.bound=dict(active_weapon_full_handle=456,weapon_entity=self.entity)
        self.reader=SimpleNamespace(client=self.base,modules={'client.dll':dict(sha256='a')},bound_actor=lambda *_:dict(self.bound))
        self.actor=dict(index=381,source_wire_handle=123,**self.bound)
        self.numbers.update({self.entity+0x10:1338637359,self.entity+0x20:1,self.entity+0x70:519,
                             self.entity+0x74:1,self.entity+0x200:0,self.entity+0x204:0,self.entity+0x208:0.,self.entity+0x20c:-1})
        for p in [patch.object(target.io,'document',return_value=(dict(path='profile'),self.profile)),
                  patch.object(target,'pointer',side_effect=lambda _,address,*args:self.pointers[address]),
                  patch.object(target,'number',side_effect=lambda _,address,*args:self.numbers[address]),
                  patch.object(target,'string',side_effect=lambda _,address:self.strings[address])]:
            p.start();self.addCleanup(p.stop)

    def test_inline_item_chain_and_uint16_identity_are_loaded(self):
        row=target.weapon_identity(self.reader,self.actor)
        self.assertEqual(row['values']['m_iItemDefinitionIndex'],519)
        self.assertEqual(row['values']['m_nSubclassID'],1338637359);self.assertTrue(row['two_pass_equal'])
        self.assertTrue(any(call.args[-1]=='H' for call in target.number.call_args_list))

    def test_wrong_module_or_reused_weapon_generation_is_rejected(self):
        self.profile['client']['sha256']='b'
        with self.assertRaisesRegex(ValueError,'Current complete'):target.weapon_identity(self.reader,self.actor)
        self.profile['client']['sha256']='a';self.bound['active_weapon_full_handle']=457
        with self.assertRaisesRegex(ValueError,'lifetime'):target.weapon_identity(self.reader,self.actor)

    def test_nonfinite_wear_and_duplicate_fields_are_rejected(self):
        self.numbers[self.entity+0x208]=float('inf')
        with self.assertRaisesRegex(ValueError,'Nonfinite'):target.weapon_identity(self.reader,self.actor)
        del self.reader._weapon_identity_fields
        fields=self.profile['classes']['C_EconEntity']['fields'];fields.append(fields[0])
        with self.assertRaisesRegex(ValueError,'Duplicate'):target.weapon_identity(self.reader,self.actor)


if __name__=='__main__':unittest.main()

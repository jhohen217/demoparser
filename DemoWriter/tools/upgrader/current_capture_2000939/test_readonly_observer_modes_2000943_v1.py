from types import SimpleNamespace
import unittest
from unittest.mock import patch
from . import readonly_observer_modes_2000943_v1 as target


class ObserverEnumWitnessTests(unittest.TestCase):
    def setUp(self):
        self.base=0x100000;self.pointers={};self.numbers={};self.strings={}
        entries=[]
        for index,(name,value) in enumerate([('OBS_MODE_IN_EYE',2),('OBS_MODE_CHASE',3),('NUM_OBSERVER_MODES',5)]):
            slot=0x200+index*32;name_rva=0x501+index*64
            entries.append(dict(name=name,value=value,record_rva=hex(slot),name_rva=hex(name_rva)))
            self.pointers[self.base+slot]=self.base+name_rva
            self.strings[self.base+name_rva]=name;self.numbers[self.base+slot+8]=value
        self.profile=dict(schema='native-observer-modes.2000943.v1',client=dict(sha256='A'*64),entries=entries,observer_fields=[])
        for index,(name,offset) in enumerate([('m_iObserverMode',0x48),('m_hObserverTarget',0x4c)]):
            slot=0x800+index*32;name_ptr=self.base+0x901+index*64
            self.profile['observer_fields'].append(dict(name=name,offset=offset,field_record_rva=hex(slot)))
            self.pointers[self.base+slot]=name_ptr;self.strings[name_ptr]=name;self.numbers[self.base+slot+16]=offset
        self.reader=SimpleNamespace(client=self.base,modules={'client.dll':dict(sha256='A'*64)})
        for p in [patch.object(target.io,'document',return_value=(dict(path='enum.json'),self.profile)),
                  patch.object(target,'pointer',side_effect=lambda _,address,*args:self.pointers[address]),
                  patch.object(target,'string',side_effect=lambda _,address:self.strings[address]),
                  patch.object(target,'number',side_effect=lambda _,address,fmt:self.numbers[address])]:
            p.start();self.addCleanup(p.stop)

    def test_loaded_current_enum_and_mode_field_are_required(self):
        self.assertEqual(target.validate_observer_modes(self.reader),dict(path='enum.json'))
        self.numbers[self.base+0x200+8]=4
        with self.assertRaisesRegex(ValueError,'observer enum differs'):target.validate_observer_modes(self.reader)

    def test_bad_field_offset_cannot_keep_old_mode_interpretation(self):
        self.numbers[self.base+0x800+16]=0x40
        with self.assertRaisesRegex(ValueError,'observer field differs'):target.validate_observer_modes(self.reader)

    def test_camera_target_must_bracket_the_same_pawn_generation(self):
        actor=dict(source_wire_handle=143,pawn_full_handle=287)
        witness=dict(mode=3,target_wire_handle=143,target_full_handle=287)
        target.require_follow_target(witness,witness,3,actor)
        for key,value in [('mode',2),('target_wire_handle',144),('target_full_handle',288)]:
            changed=dict(witness);changed[key]=value
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError,'pawn generation'):
                    target.require_follow_target(witness,changed,3,actor)
                with self.assertRaisesRegex(ValueError,'pawn generation'):
                    target.require_follow_target(changed,witness,3,actor)


if __name__=='__main__':unittest.main()

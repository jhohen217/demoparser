import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from . import readonly_hud_links_2000943_v1 as target


class HudHandleLinkTests(unittest.TestCase):
    def setUp(self):
        self.profile=json.loads(target.PROFILE.read_text());base=0x100000;self.numbers={};self.pointers={};self.strings={}
        self.reader=SimpleNamespace(client=base,modules={'client.dll':dict(sha256=target.CLIENT_SHA)})
        for i,(name,cls) in enumerate(self.profile['classes'].items()):
            record=base+int(cls['class_record_rva'],16);field=cls['fields'][0];slot=base+int(field['field_record_rva'],16)
            cp=0x500000+i*100;fp=0x600000+i*100
            self.pointers.update({record+8:cp,record+48:slot,slot:fp});self.strings.update({cp:name,fp:field['name']})
            self.numbers.update({record+32:cls['size'],record+36:cls['field_count'],slot+16:field['offset']})
        self.actor=dict(pawn_entity=0x700000,weapon_entity=0x800000)
        self.pointers[base+target.CHUNKS]=0x900000
        self.numbers.update({0x700000+0x1dd8:0x14001,0x800000+0x18d8:0x24002})
        self.identities={0xa00000:dict(full_handle=0x14001,record=0xc00000,rtti=dict(type_name='.?AVC_CS2HudModelArms@@')),
                         0xb00000:dict(full_handle=0x24002,record=0xd00000,rtti=dict(type_name='.?AVC_CS2HudModelWeapon@@'))}
        for p in [patch.object(target.io,'document',return_value=({},self.profile)),
                  patch.object(target,'pointer',side_effect=lambda _,a,*args:self.pointers[a]),
                  patch.object(target,'number',side_effect=lambda _,a,*args:self.numbers[a]),
                  patch.object(target,'string',side_effect=lambda _,a:self.strings[a]),
                  patch.object(target,'resolve',side_effect=lambda _,c,h:(0xa00000,0xc00000) if h==0x14001 else (0xb00000,0xd00000)),
                  patch.object(target,'scene_owner',side_effect=lambda _,e:copy.deepcopy(self.identities[e]))]:
            p.start();self.addCleanup(p.stop)

    def test_follows_full_client_only_handles_not_model_path_guesses(self):
        r=target.hud_links(self.reader,self.actor)
        self.assertEqual(r['models']['hud_weapon']['identity']['full_handle'],0x24002)
        self.assertEqual([c.args[2] for c in target.resolve.call_args_list],[0x14001,0x24002])

    def test_reused_handle_or_wrong_type_is_rejected(self):
        self.identities[0xb00000]['full_handle']=0x34002
        with self.assertRaisesRegex(ValueError,'generation/type'):target.hud_links(self.reader,self.actor)
        self.identities[0xb00000]['full_handle']=0x24002;self.identities[0xb00000]['rtti']['type_name']='.?AVC_AK47@@'
        with self.assertRaisesRegex(ValueError,'generation/type'):target.hud_links(self.reader,self.actor)

    def test_wrong_client_or_field_offset_is_rejected(self):
        self.reader.modules['client.dll']['sha256']='old'
        with self.assertRaisesRegex(ValueError,'Current complete'):target.hud_links(self.reader,self.actor)
        self.reader.modules['client.dll']['sha256']=target.CLIENT_SHA
        cls=self.profile['classes']['C_EconEntity'];slot=self.reader.client+int(cls['fields'][0]['field_record_rva'],16)
        self.numbers[slot+16]+=4
        with self.assertRaisesRegex(ValueError,'Loaded HUD handle'):target.hud_links(self.reader,self.actor)

    def test_unset_optional_weapon_handle_is_preserved_without_inventing_a_link(self):
        self.numbers[0x800000+0x18d8]=0xffffffff
        row=target.hud_links(self.reader,self.actor,strict=False)
        self.assertIn('hud_arms',row['models']);self.assertNotIn('hud_weapon',row['models'])
        self.assertEqual(row['errors'][0]['full_handle'],0xffffffff)
        self.assertEqual(row['raw_handles'][1]['full_handle'],0xffffffff)


if __name__=='__main__':unittest.main()

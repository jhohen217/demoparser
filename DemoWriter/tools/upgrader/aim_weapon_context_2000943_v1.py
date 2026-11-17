"""Select current Aim grip contexts from installed weapon metadata.

The pinned table was derived from the native ID classifier and compiled VData,
including shared gun families and knife designs. It is not a per-weapon recipe
bank. Unknown names fail explicitly. Pose history, action blends and item/model
identity remain separate requirements.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io

PROFILE=Path(__file__).parent/'profiles/aim_weapon_context_2000943_v2.json'
PROFILE_SHA='28CB46F3A0FCF7C7F973234DA94E6A2DDDB0DF551D7358B0F8B9046F038430B1'


class AimWeaponContexts:
    @staticmethod
    def cold_context():
        """A constructed or explicitly initialized native Aim node.

        Current constructor704f95 writes the qword at+b0 to0x3e4ccccd,
        zeroing category/subtype bytes+b6/b7. Initialization704d9c also
        clears both bytes. Retain previous context unless one of these
        lifecycle conditions is proved; a serialization checkpoint alone
        does not justify resetting the source pass.
        """
        return dict(category=0,type=0)

    @classmethod
    def current(cls):
        ref,p=io.document(PROFILE)
        io.require(ref['sha256']==PROFILE_SHA and p['schema']=='current-aim-weapon-context-profile.2000943.v2',
                   'Exact current Aim weapon-context profile required')
        client=io.pin(io.GAME/'csgo/bin/win64/client.dll');vpk=io.pin(io.GAME/'csgo/pak01_dir.vpk')
        for actual,expected in((client,p['client']),(vpk,p['vpk'])):
            io.require(all(actual[k]==expected[k]for k in('bytes','sha256')),
                       'Aim weapon-context installed build or assets differ')
        result=cls();result.profile=ref;result.client=client;result.vpk=vpk
        result._weapons={}
        for name,row in p['weapons'].items():
            io.require(name.startswith('weapon_')and type(row['category'])is int and 0<row['category']<8
                       and (row['type']is None or type(row['type'])is int and 0<=row['type']<32)
                       and row['type_assigned']==(row['type']is not None),'Bounded typed Aim weapon context required')
            result._weapons[name]=(row['category'],row['type'])
        io.require(result._weapons and not set(result._weapons)&set(p['unsupported']),
                   'Disjoint supported Aim weapon identities required')
        return result

    def get(self,weapon,*,previous):
        io.require(type(weapon)is str and weapon in self._weapons,
                   'Unqualified current Aim weapon identity: '+str(weapon))
        io.require(type(previous)is dict and type(previous.get('category'))is int and 0<=previous['category']<8
                   and type(previous.get('type'))is int and 0<=previous['type']<32,
                   'Explicit previous Aim context or justified lifetime seed required')
        category,kind=self._weapons[weapon]
        return dict(category=category,type=previous['type']if kind is None else kind)

    def check_unchanged(self):
        io.require(io.pin(PROFILE)==self.profile and io.pin(self.client['path'])==self.client
                   and io.pin(self.vpk['path'])==self.vpk,'Aim weapon-context inputs changed')

    def receipt(self):
        self.check_unchanged()
        return dict(profile=self.profile,client=self.client,vpk=self.vpk,
                    known_weapon_names=len(self._weapons),animation_qualified=False)

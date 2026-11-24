"""Protect prop bindings and legacy first-use cache behavior for isolated bodies."""
import unittest
from tools import augment_ag2_schema as a
from tools.restore_probe import encvar
from .weapon_follower_schema_v1 import BODYGROUP_TYPE, bodygroup_paths, extend


def fixture(*,prop_first=False,extra_version=False):
    names=[a.TARGET,'m_hModel','uint64','m_nAnimationAlgorithm','AnimationAlgorithm_t',
           'm_nSecondarySkeletonMasterCount','int32','m_animationController',
           'CBodyComponent','CAK47','CPhysicsProp','CKnife','m_nBodyGroupChoices',BODYGROUP_TYPE]
    def field(typ,name,**extra):
        return encvar(8)+encvar(names.index(typ))+encvar(16)+encvar(names.index(name))+b''.join(encvar(int(k)*8)+encvar(v) for k,v in extra.items())
    descriptors=[field('uint64','m_hModel'),field('AnimationAlgorithm_t','m_nAnimationAlgorithm'),
                 field('int32','m_nSecondarySkeletonMasterCount'),field(a.TARGET,'CBodyComponent',**{'7':0,'8':0}),
                 field(BODYGROUP_TYPE,'m_nBodyGroupChoices')]
    def ser(name,version,fields):
        return encvar(8)+encvar(names.index(name))+encvar(16)+encvar(version)+b''.join(encvar(24)+encvar(i) for i in fields)
    classes=[ser('CAK47',0,[3]),ser('CPhysicsProp',0,[3])]
    if prop_first:classes.reverse()
    serializers=[ser(a.TARGET,0,[0]),*classes,ser(a.TARGET,4,[0,1,2,4]),ser(a.TARGET,5,[0]),ser('CKnife',0,[3])]
    if extra_version:serializers.append(ser(a.TARGET,6,[0]))
    return b''.join(a.packed(1,x) for x in serializers)+b''.join(a.packed(2,x.encode()) for x in names)+b''.join(a.packed(3,x) for x in descriptors)


def legacy_bound_widths(flat):
    # Independent consumer model of the existing parser's name/first-use cache.
    sy,serializers,descriptors,_=a.unpack(flat);latest={};cached={};widths={}
    for raw in serializers:
        name=sy[a.one(raw,1)];fields=[v for t,w,v,r in a.fields(raw) if t==3]
        for index in fields:
            nested=next((v for t,w,v,r in a.fields(descriptors[index]) if t==7),None)
            if nested is not None:
                cached.setdefault(index,latest[sy[nested]])
                widths[name]=cached[index]
        latest[name]=len(fields)
    return widths


class FollowerSchemaControls(unittest.TestCase):
    def test_weapon_clones_do_not_extend_unrelated_prop(self):
        raw=fixture();changed,proof=extend(raw,{'CAK47','CKnife'})
        self.assertEqual(legacy_bound_widths(changed),{'CAK47':3,'CPhysicsProp':1,'CKnife':3})
        self.assertEqual(proof['new_body_version'],6)
        self.assertEqual(a.unpack(raw)[3][a.TARGET,0][1],a.unpack(changed)[3][a.TARGET,0][1])

    def test_intervening_old_body_user_refuses_unsafe_reordering(self):
        with self.assertRaisesRegex(ValueError,'intervening'):
            extend(fixture(prop_first=True),{'CAK47','CKnife'})

    def test_existing_version_is_never_overwritten(self):
        changed,proof=extend(fixture(extra_version=True),{'CAK47','CKnife'})
        self.assertEqual(proof['new_body_version'],7)
        self.assertIn((a.TARGET,6),a.unpack(changed)[3])

    def test_bodygroup_only_binds_selected_weapon_without_follower_fields(self):
        original = fixture()
        self.assertEqual(bodygroup_paths(original, {'CAK47', 'CKnife'}), {})
        changed, proof = extend(original, {'CAK47'}, names=('m_nBodyGroupChoices',))
        self.assertEqual(legacy_bound_widths(changed), {'CAK47': 2, 'CPhysicsProp': 1, 'CKnife': 1})
        self.assertEqual(proof['added_fields'], ['m_nBodyGroupChoices'])
        self.assertEqual(proof['classes']['CAK47']['paths'], {'m_nBodyGroupChoices': [0, 1]})
        self.assertEqual(bodygroup_paths(changed, {'CAK47', 'CKnife'}), {'CAK47': [0, 1]})


if __name__=='__main__':unittest.main()

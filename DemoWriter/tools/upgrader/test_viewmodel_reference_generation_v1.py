import unittest

from .audit_viewmodel_switches_v1 import require_weapon_generation


class ViewmodelReferenceGenerationTests(unittest.TestCase):
    def test_outer_label_still_requires_an_independently_matching_living_create(self):
        row=dict(handle=str((248<<14)|479),weapon_class='CKnife',resolution='exact_handle',handle_proof='m_hOuter')
        old=dict(entity=479,tick=1,kind='create',serial=247,class_name='CPhysicsPropMultiplayer')
        deleted=dict(old,tick=10,kind='delete')
        current=dict(old,tick=20,serial=248,class_name='CKnife')
        self.assertEqual(require_weapon_generation(row,21,[old,deleted,current]),current)
        for tick,events in ((9,[old]),(11,[old,deleted]),(21,[old,deleted]),(20,[dict(deleted,tick=20),current])):
            with self.assertRaises(ValueError):require_weapon_generation(row,tick,events)

    def test_checkpoint_repeat_of_same_generation_is_valid_but_index_snapshot_is_not(self):
        event=dict(entity=479,tick=1,kind='create',serial=248,class_name='CKnife')
        row=dict(handle=str((248<<14)|479),weapon_class='CKnife',resolution='exact_handle',handle_proof='entity_serial')
        self.assertEqual(require_weapon_generation(row,10,[event,dict(event,tick=10)]),dict(event,tick=10))
        with self.assertRaises(ValueError):require_weapon_generation(dict(row,handle_proof='index_snapshot'),10,[event])


if __name__=='__main__':unittest.main()

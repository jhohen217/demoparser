import unittest

from .audit_locomotion_bank_transitions_v1 import phase_steps, sample


TOPOLOGY = 'd4211c88706402a20aca2e204ca76501'
ROLES = {4: ('run_ne','pistol'), 5: ('walk_ne','pistol'), 6: ('walk_n','pistol')}


def recipe_row(*, first_masked=False):
    word, at = 0, 32
    for index in (4,5,6):
        word |= index << at
        at += 10
        word |= 62000 << at
        at += 16
        if index != 4:
            word |= 70 << at
            if index == 5 and first_masked:
                word |= 1 << (at+8)
            at += 9
    payload = word.to_bytes((at+7)//8, 'little')
    return dict(topology_hex=TOPOLOGY, payload_len=str(len(payload)), tick='11', slot='2',
                active_weapon_handle='1234', flags='1', duck_amount='0.0',
                body_x='1', body_y='2', body_z='3',
                **{f'b{i}':str(value) for i,value in enumerate(payload)})


class LocomotionBankTests(unittest.TestCase):
    def test_prefix_separates_directions_bank_and_phases(self):
        row = sample(recipe_row(), ROLES, 10)
        self.assertEqual(row['directions'], ['run_ne','walk_ne','walk_n'])
        self.assertEqual(row['bank'], 'pistol')
        self.assertEqual(row['weights'], [70,70])
        self.assertEqual(row['phase'], [62000]*3)
        self.assertEqual(row['position'], [1.,2.,3.])

    def test_mask_and_unknown_or_mixed_roles_are_excluded(self):
        self.assertIsNone(sample(recipe_row(first_masked=True), ROLES, 10))
        self.assertIsNone(sample(recipe_row(), {**ROLES, 6:('walk_n','rifle')}, 10))
        self.assertIsNone(sample(recipe_row(), {4:ROLES[4], 5:ROLES[5]}, 10))

    def test_wrap_is_a_small_forward_step(self):
        before, after = {'phase':[65000,20000]}, {'phase':[500,1024]}
        self.assertEqual(phase_steps(before, after), [1036,-18976])


if __name__ == '__main__':
    unittest.main()

import unittest

from .build_jump_idle_blend_probe_v1 import jump_idle_field


def recipe(extra_direction=False):
    tasks = []

    def add(kind, *dependencies):
        tasks.append(dict(index=len(tasks), type_id=kind, dependencies=list(dependencies)))

    for _ in range(4):
        add(1)
    add(7, 2, 3)
    add(1)
    add(7, 4, 5)
    add(1)
    add(1)
    add(7, 7, 8)
    clips = {5:'idle_rifle', 7:'jump_w_rifle', 8:'jump_n_rifle'}
    if extra_direction:
        add(1)
        clips[10] = 'jump_stand_rifle'
        add(7, 9, 10)
    outer = len(tasks)
    add(7, 6, outer-1)
    fields = {'task6.blend.weight_raw8':dict(raw=20, width=8),
              f'task{outer}.blend.weight_raw8':dict(raw=40, width=8)}
    return tasks, clips, fields


class JumpIdleBlendTests(unittest.TestCase):
    def test_targets_same_ground_fade_as_the_air_subtree_changes(self):
        for extra_direction in (False, True):
            with self.subTest(extra_direction=extra_direction):
                tasks, clips, fields = recipe(extra_direction)
                self.assertIs(jump_idle_field(tasks, clips, fields, 0),
                              fields['task6.blend.weight_raw8'])

    def test_excludes_an_additive_sampler_from_the_air_subtree(self):
        tasks, clips, fields = recipe(True)
        clips[10] = 'jump_additive_start_rifle'
        with self.assertRaisesRegex(ValueError, 'Directional rifle jump subtree required'):
            jump_idle_field(tasks, clips, fields, 0)

    def test_requires_the_observed_outer_fade(self):
        tasks, clips, fields = recipe()
        fields['task10.blend.weight_raw8']['raw'] = 41
        with self.assertRaisesRegex(ValueError, 'Outer jump blend'):
            jump_idle_field(tasks, clips, fields, 0)

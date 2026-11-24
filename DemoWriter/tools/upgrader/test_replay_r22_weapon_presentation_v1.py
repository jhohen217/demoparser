from pathlib import Path
import unittest
from unittest.mock import patch

from . import replay_r22_weapon_presentation_v1 as chain


class R22WeaponPresentationTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(path='original.dem', sha256=chain.SOURCE_SHA, bytes=1)
        self.receiver = dict(path='body.dem', sha256='body', bytes=2)
        mesh_demo = dict(path='mesh.dem', sha256='mesh', bytes=3)
        self.final = dict(path='final.dem', sha256='final', bytes=4)
        self.plan = dict(schema=chain.SCHEMA, **{name: dict(path=f'{name}.json')
                         for name in ('body', 'meshes', 'render_gate', 'playback', 'seeks', 'native_hud',
                                      'native_chase', 'chase_control')})
        self.mesh = dict(schema='weapon-bodygroups-upgrade.v1', source=self.source, input=self.receiver,
                         output=mesh_demo, discovery=True, unmatched=[], excluded_creates=[],
                         events_preserved=2, physical_creates_checked=1, choices=[{'value': [0]}])
        self.render = dict(schema='movement-render-gate-upgrade.v1', source=self.source, input=mesh_demo,
                           output=self.final, reference=dict(path='stock.dem', sha256='stock', bytes=10),
                           events_preserved=2, verified_marker_fields=1)

    def test_mesh_requires_nonempty_choices_and_every_physical_copy(self):
        chain.checked_mesh(self.mesh, self.source, 2, 1)
        for changed in ({'choices': [{'value': []}]}, {'physical_creates_checked': 2},
                        {'excluded_creates': [{'$sample': 1281}]}, {'events_preserved': 1}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, 'weapon creation evidence'):
                chain.checked_mesh(self.mesh | changed, self.source, 2, 1)

    def test_first_person_failure_stops_before_body_replay(self):
        playback = dict(report=self.plan['playback'], plan=self.plan['seeks'])
        hud = dict(native=self.plan['native_hud'], passed=False,
                   rows=[dict(label=2850, passed=False, checks={'visible_response': False})])
        with (patch.object(chain, 'fresh_directory', return_value=Path('unused')),
              patch.object(chain.io, 'pin'),
              patch.object(chain.body, 'read_retained', side_effect=[dict(schema=chain.body.SCHEMA), self.mesh,
                                                                   self.render]),
              patch.object(chain.body, 'checked_inputs', return_value=(None, None, None,
                                                                       {'candidate': self.receiver}, None, 2)),
              patch.object(chain, 'pin_demo', side_effect=[self.mesh['output'], self.final, self.render['reference']]),
              patch.object(chain, 'checked_playback', return_value=playback),
              patch.object(chain.hud, 'audit', return_value=hud) as audit,
              patch.object(chain.body, 'replay') as rebuild,
              self.assertRaisesRegex(ValueError, 'first-person evidence must pass')):
            chain.replay(self.source, {}, self.plan, Path('unused'))
        audit.assert_called_once_with(Path('final.dem'), Path('native_hud.json'), chain.HUD_PLAN)
        rebuild.assert_not_called()

    def test_other_legacy_sources_do_not_enter_the_r22_route(self):
        with (patch.object(chain, 'fresh_directory'), patch.object(chain.body, 'read_retained') as read,
              self.assertRaisesRegex(ValueError, 'original r22 source')):
            chain.replay(dict(self.source, sha256='different Nuke demo'), {}, self.plan, Path('unused'))
        read.assert_not_called()

    def test_chase_gate_requires_rendering_on_every_native_frame(self):
        edge = 6091
        client = {'sha256': 'current'}
        labels = [tick for tick in range(edge-4, edge+13) for _ in range(4)]
        rows = [dict(label=tick, frame=index, render={'pawn': 1, 'weapon': 1}, marker=1,
                     item=49 if tick < edge else 9, attachment_distance=index/3,
                     held=10 if tick < edge else 11, pawn_model=chain.PHOENIX,
                     weapon_model=chain.C4_MODEL if tick < edge else chain.AWP_MODEL)
                for index, tick in enumerate(labels)]
        report = dict(demo=self.final, state='observations_collected', failures=[], owned_process_closed=True,
                      process_exit_code=0, alias_removed=True, source_unchanged=True, runtime_unchanged=True,
                      adapter_sources_unchanged=True, demo_prediction_control_restored=True, frames_saved=0,
                      process_memory_writes=0, engine_function_calls=0, dll_injection=False,
                      modules={'client.dll': client}, continuous_opening=dict(
                          prediction=1, edge=edge, samples=rows, expected_knife=10, expected_rifle=11,
                          entry=dict(stable_paused_label=True, destination=edge-12)))
        self.assertEqual(chain.chase_attachment(report, self.final, client, edge), 67/3)
        rows[16]['render']['weapon'] = 0
        with self.assertRaisesRegex(ValueError, 'lacks rendered pawn or weapon'):
            chain.chase_attachment(report, self.final, client, edge)
        rows[16]['render']['weapon'] = 1
        rows[16]['frame'] += 1
        with self.assertRaisesRegex(ValueError, 'every predicted C4-to-AWP frame'):
            chain.chase_attachment(report, self.final, client, edge)


if __name__ == '__main__':
    unittest.main()

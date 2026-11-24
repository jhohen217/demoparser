from pathlib import Path
import unittest
from unittest.mock import patch

from ..source2_resource_id import resource_id
from . import replay_weapon_presentation_v1 as chain


class WeaponPresentationChainTests(unittest.TestCase):
    def setUp(self):
        self.source = {'path': 'source.dem', 'sha256': 'source', 'bytes': 1}
        receiver = {'path': 'receiver.dem', 'sha256': 'receiver', 'bytes': 2}
        rebuilt = {'path': 'retired-copy.dem', 'sha256': 'draw', 'bytes': 3}
        mesh_input = dict(rebuilt, path='retained-draw.dem')
        output = {'path': 'output.dem', 'sha256': 'mesh', 'bytes': 4}
        self.plan = dict(schema=chain.SCHEMA, **{name: {'path': name + '.json'} for name in chain.PLAN_FIELDS})
        source_link = dict(source=self.source, events_preserved=24)
        self.records = {
            'render_gate.json': dict(source_link, schema='movement-render-gate-upgrade.v1', output=receiver),
            'draw_carry.json': dict(source_link, schema='settled-draw-carry-upgrade.v1', input=receiver, output=rebuilt,
                                    upstream=self.plan['render_gate']),
            'bodygroups.json': dict(source_link, schema='weapon-bodygroups-upgrade.v1', input=mesh_input, output=output,
                                    discovery=True, unmatched=[], excluded_creates=[]),
        }
        self.retained_demos = {row['path']: row for row in (receiver, output)}

    def checked(self):
        with patch.object(chain, 'read_retained', side_effect=lambda ref: self.records[ref['path']]):
            with patch.object(chain, 'pin_demo', side_effect=self.retained_demos.__getitem__):
                return chain.checked_inputs(self.source, self.plan)

    def test_retired_draw_copy_may_bind_by_exact_bytes(self):
        draw, mesh = self.checked()
        self.assertNotEqual(draw['output']['path'], mesh['input']['path'])
        self.assertEqual(draw['output']['sha256'], mesh['input']['sha256'])

    def test_different_receiver_or_partial_inventory_is_rejected(self):
        mesh = self.records['bodygroups.json']
        with patch.dict(mesh['input'], sha256='unrelated'):
            with self.assertRaisesRegex(ValueError, 'same source and receiver chain'):
                self.checked()
        with patch.dict(mesh, unmatched=[{'actor': [41, 25, 7]}]):
            with self.assertRaisesRegex(ValueError, 'complete bodygroup receipts'):
                self.checked()

    def test_failed_hud_gate_cannot_complete_the_chain(self):
        playback = dict(report=self.plan['playback'], plan=self.plan['seek_plan'])
        result = dict(native=self.plan['native_hud'], plan=self.plan['hud_plan'], passed=False)
        with patch.object(chain, 'checked_playback', return_value=playback):
            with patch.object(chain.hud, 'audit', return_value=result) as audit:
                with self.assertRaisesRegex(ValueError, 'first-person HUD evidence must pass'):
                    chain.native_evidence(self.records['bodygroups.json']['output'], self.plan)
        audit.assert_called_once_with(Path('output.dem'), Path('native_hud.json'), Path('hud_plan.json'))

    def test_current_native_gate_checks_published_weapon_inventory(self):
        playback = dict(report=self.plan['playback'], plan=self.plan['seek_plan'])
        result = dict(native=self.plan['native_hud'], plan=self.plan['hud_plan'], passed=True)
        mesh = self.records['bodygroups.json']
        cases = [{'item': 60, 'model': 'weapon_m4a1_silencer.vmdl'}]
        mesh['choices'] = [dict(asset=['CWeaponM4A1', 60, resource_id(cases[0]['model']), 0, 1], value=[0])]
        mesh['physical_creates_checked'] = 1
        with (patch.object(chain, 'checked_playback', return_value=playback),
              patch.object(chain.hud, 'audit', return_value=result),
              patch.object(chain, 'read_retained', return_value={'cases': cases})):
            _, proof = chain.native_evidence(mesh['output'], self.plan, mesh=mesh)
            self.assertEqual(proof['inventory'], dict(weapon_classes=1, item_models=1, physical_creates=1))
            mesh['choices'].append(dict(asset=['CAK47', 7, resource_id('weapon_ak47.vmdl'), 0, 1], value=[0]))
            mesh['physical_creates_checked'] = 2
            with self.assertRaisesRegex(ValueError, 'First-person plan omits inventory.+CAK47'):
                chain.native_evidence(mesh['output'], self.plan, mesh=mesh)

    def test_native_plan_must_preserve_every_reviewed_regression_sample(self):
        source_sha, profile_path = next(iter(chain.HUD_REGRESSION_PROFILES.items()))
        profile_ref, profile = chain.document(profile_path)
        source = dict(self.source, sha256=source_sha)
        cases = profile['cases']
        _, supplied = chain.document(profile_path.with_name('first_person_full_inventory_regression_14055_nuke.json'))
        self.assertGreater(len(supplied['cases']), len(cases))
        with patch.object(chain, 'read_retained', return_value=supplied):
            self.assertEqual(chain.checked_hud_scope(source, self.plan['hud_plan']), profile_ref)
            supplied['cases'] = cases[:-1]
            with self.assertRaisesRegex(ValueError, str(cases[-1]['label'])):
                chain.checked_hud_scope(source, self.plan['hud_plan'])
            supplied['cases'] = [*cases[:-1], dict(cases[-1], min_toggle_pixels=1)]
            with self.assertRaisesRegex(ValueError, str(cases[-1]['label'])):
                chain.checked_hud_scope(source, self.plan['hud_plan'])

    def test_current_client_plan_requires_full_inventory(self):
        source_sha, profile_path = next(iter(chain.HUD_REGRESSION_PROFILES.items()))
        _, partial = chain.document(profile_path)
        source = dict(self.source, sha256=source_sha)
        with patch.object(chain, 'read_retained', return_value=partial):
            with self.assertRaisesRegex(ValueError, 'omits or changes required samples'):
                chain.checked_hud_scope(source, self.plan['hud_plan'], full=True)

    def test_timing_regeneration_requires_a_body_rebuild_plan(self):
        with (patch.object(chain, 'fresh_directory'),
              patch.object(chain.io, 'pin'),
              patch.object(chain, 'checked_inputs', return_value=(None, None)),
              patch.object(chain, 'native_evidence') as native,
              self.assertRaisesRegex(ValueError, 'Source timing regeneration requires a body rebuild plan')):
            chain.replay(self.source, {}, self.plan, Path('unused'), rebuild_timing=True)
        native.assert_not_called()


if __name__ == '__main__':
    unittest.main()

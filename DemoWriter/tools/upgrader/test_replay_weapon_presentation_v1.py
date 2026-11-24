from pathlib import Path
import unittest
from unittest.mock import patch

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


if __name__ == '__main__':
    unittest.main()

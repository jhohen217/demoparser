import unittest
from unittest.mock import Mock, patch

from . import plan_grounded_phase_carries_v1 as plan


def window():
    phases = [19000, 20000, *(1000+1500*i for i in range(85))]
    rows = [dict(tick=98+i, slot='1', topology='01', payload=((phase % 65536).to_bytes(2,'little')+bytes([i>=2])).hex(),
                 life_state='0', flags='1', active_weapon_handle='439') for i,phase in enumerate(phases)]
    edge = dict(tick=100, pawn=395, serial=21, source_active_weapon=439,
                banks=['knife','rifle'], directions=['run_n','run_ne'])
    return dict(edge=edge, rows=rows)


def recipe(pose, _mapping):
    value = pose['b0'] + 256*pose['b1']
    return value, pose['b2']


def prefix(value, bank_flag, _context):
    bank = 'rifle' if bank_flag else 'knife'
    return [{'raw':value}], [('run_n',bank),('run_ne',bank)]


class GroundedPhasePlanTests(unittest.TestCase):
    @patch.object(plan,'read_recipe',side_effect=recipe)
    @patch.object(plan,'grounded_prefix',side_effect=prefix)
    def test_selects_rejoin_during_sustained_grounded_run(self, _prefix, _recipe):
        fixture = window()
        fixture['rows'] = fixture['rows'][:64]
        result = plan.observe(fixture, Mock(context=lambda _: {}))
        self.assertEqual(result['disposition'], 'shape_candidate')
        self.assertEqual(result['first'],100)
        self.assertEqual(result['rejoin'],160)

    @patch.object(plan,'read_recipe',side_effect=recipe)
    @patch.object(plan,'grounded_prefix',side_effect=prefix)
    def test_refuses_to_bridge_missing_packet_before_rejoin(self, _prefix, _recipe):
        fixture = window()
        fixture['rows'].pop(20)
        result = plan.observe(fixture, Mock(context=lambda _: {}))
        self.assertEqual(result['disposition'], 'insufficient_grounded_phase')
        self.assertEqual(result['barrier'], 'pose_gap')

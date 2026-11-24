from pathlib import Path
import tempfile
import unittest
from .plan_source_weapon_probes_v1 import choose_points, class_and_packet_index, field_paths
from .current_capture_2000939.weapon_probe_schedule_2000943_v1 import filter_ticks


class SourceWeaponProbePlanTests(unittest.TestCase):
    def test_tick_one_is_an_observation_only_with_an_ordinary_packet(self):
        prefix = b'PBDEMS2\0' + bytes(8)
        classes = b'\x0a\x05\x08\x01\x12\x01X'
        prefix += bytes([5, 0, len(classes)]) + classes
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'opening.dem'
            for command, expected in ((7, [1, 2]), (13, [2])):
                with self.subTest(command=command):
                    path.write_bytes(prefix + bytes([command, 1, 0, 7, 2, 0]))
                    self.assertEqual(class_and_packet_index(path), ({'X': 1}, expected))
                    self.assertEqual(class_and_packet_index(path, include_opening_checkpoint=True),
                                     ({'X': 1}, [1, 2]))

    def test_one_weapon_group_still_preserves_all_players_and_match_thirds(self):
        roster=[dict(pawn=i) for i in (20,30,40)]
        rows=[dict(pawn=pawn,tick=tick,start=tick-10,end=tick+10,
                   weapon_class='CAK47',subclass=7) for pawn,tick in [(20,100),(30,500),(40,900)]]
        selected=choose_points(rows,roster,1000)
        self.assertEqual({r['pawn'] for r in selected},{20,30,40})
        self.assertEqual(len(selected),3)

    def test_an_unrepresented_player_is_a_gap_not_a_silent_pass(self):
        rows=[dict(pawn=20,tick=tick,start=tick,end=tick+1,
                   weapon_class='CAK47',subclass=7) for tick in (100,500,900)]
        with self.assertRaisesRegex(ValueError,'No living held source window'):
            choose_points(rows,[dict(pawn=20),dict(pawn=30)],1000)

    def test_resident_paths_are_discovered_and_ambiguity_is_rejected(self):
        rows=[dict(field_name='CCSPlayerPawn.Services.m_hActiveWeapon',field_path=[91,3])]
        self.assertEqual(field_paths(rows,['m_hActiveWeapon']),{'m_hActiveWeapon':[91,3]})
        with self.assertRaisesRegex(ValueError,'Unique resident'):
            field_paths(rows+[dict(field_name='Other.m_hActiveWeapon',field_path=[2])],['m_hActiveWeapon'])

    def test_running_start_selection_preserves_requested_order(self):
        points = [dict(tick=4, pawn=10), dict(tick=8, pawn=20), dict(tick=12, pawn=30)]
        self.assertEqual(filter_ticks(points, [12,4]), [points[2],points[0]])

    def test_ambiguous_or_repeated_running_start_is_rejected(self):
        points = [dict(tick=4, pawn=10), dict(tick=4, pawn=20), dict(tick=8, pawn=30)]
        with self.assertRaisesRegex(ValueError, 'One unambiguous source probe'):
            filter_ticks(points,[4])
        with self.assertRaisesRegex(ValueError, 'Unique source probe ticks'):
            filter_ticks(points,[8,8])


if __name__=='__main__':unittest.main()

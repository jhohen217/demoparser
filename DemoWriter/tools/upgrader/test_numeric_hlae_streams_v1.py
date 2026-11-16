import unittest
from pathlib import Path

from .numeric_hlae_streams_v1 import console_command, entity_witnesses, stream_commands, wrapper_source


class NumericHlaeStreamsTests(unittest.TestCase):
    def test_long_output_names_use_short_routes_without_truncating_settings(self):
        wrapper = Path('D:/demoparser/.scratch/demo-upgrader/render-matte-memory-probe-2000943-v1/genuine-controlled-v4/consume.py')
        commands = stream_commands('viewModelMatte', 'viewmodelAbsent', 'n6', wrapper, 6)
        self.assertTrue(all(len(command.encode('utf8')) <= 250 for command in commands))
        self.assertTrue(commands[1].endswith(' 6"'))

    def test_unsafe_transport_lengths_are_rejected_in_utf8_bytes(self):
        for value in ('x' * 251, 'é' * 126, 'one\ntwo'):
            with self.assertRaises(ValueError):
                console_command(value)

    def test_hlae_rejects_underscores_in_stream_names_before_launch(self):
        with self.assertRaises(ValueError):
            stream_commands('playersMatte', 'body_absent', 'n0', Path('D:/demoparser/.scratch/demo-upgrader/c.py'), 0)

    def test_wrapper_does_not_route_output_through_the_recording_directory(self):
        code = wrapper_source(['body', 'bodyAbsent'])
        compile(code, 'numeric-consumer-wrapper', 'exec')
        self.assertIn("with_name(n+'-metrics.json')", code)
        self.assertNotIn('AFX_STREAM_PATH', code)
        with self.assertRaises(ValueError):
            wrapper_source(['../body'])

    def test_current_hlae_weapon_class_is_generic_but_identity_is_exact(self):
        text = ('421 / 21987749 / c_cs_player_for_precache / c_cs_player_for_precache / C_CSPlayerPawn / [ 0 ]\n'
                '478 / 30671326 / weapon_fiveseven / weapon_fiveseven / C_CSWeaponBaseGun / [ 0 ]\n')
        rows = entity_witnesses(text, [421, 478])
        self.assertEqual(rows[478]['handle'], 30671326)
        self.assertEqual(rows[478]['class_name'], 'weapon_fiveseven')
        self.assertEqual(rows[478]['client_class'], 'C_CSWeaponBaseGun')
        with self.assertRaises(ValueError):
            entity_witnesses(text + text, [421, 478])
        with self.assertRaises(ValueError):
            entity_witnesses(text, [814])


if __name__ == '__main__':
    unittest.main()

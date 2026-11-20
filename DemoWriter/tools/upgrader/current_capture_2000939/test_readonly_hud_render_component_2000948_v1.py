import unittest
from types import SimpleNamespace
from unittest.mock import patch

from . import readonly_hud_render_component_2000948_v1 as probe


class HudRenderComponent(unittest.TestCase):
    def setUp(self):
        self.reader = SimpleNamespace(client=0x1000)
        self.profile = dict(primary_vtable_rva=0x200, type_name='.?AVCRenderComponent@@')
        self.offsets = dict(zip(probe.FLAGS, (0x50, 0x58, 0xa8)), m_pRenderComponent=0x338)

    def test_absent_component_is_distinct_from_disabled_rendering(self):
        with patch.object(probe, 'number', return_value=0), patch.object(probe, 'pointer') as pointer:
            self.assertEqual(probe.read_component(self.reader, 0x2000, self.profile, self.offsets),
                             {'component_present': False})
        pointer.assert_not_called()

    def test_live_component_pointer_must_survive_the_flag_read(self):
        with patch.object(probe, 'number', side_effect=[0x3000, 1, 0, 1, 0x4000]), \
             patch.object(probe, 'pointer', return_value=0x1200), \
             patch.object(probe, 'object_rtti', return_value={'type_name': self.profile['type_name']}):
            with self.assertRaisesRegex(ValueError, 'unstable render component'):
                probe.read_component(self.reader, 0x2000, self.profile, self.offsets)

    def test_loaded_component_preserves_the_three_distinct_flags(self):
        with patch.object(probe, 'number', side_effect=[0x3000, 1, 0, 1, 0x3000]), \
             patch.object(probe, 'pointer', return_value=0x1200), \
             patch.object(probe, 'object_rtti', return_value={'type_name': self.profile['type_name']}):
            self.assertEqual(probe.read_component(self.reader, 0x2000, self.profile, self.offsets), {
                'component_present': True, 'flags': dict(zip(probe.FLAGS, (1, 0, 1))),
            })

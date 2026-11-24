from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from . import replay_body_presentation_bridge_v1 as bridge


class BodyPresentationBridgeTests(unittest.TestCase):
    def test_selector_plan_compares_serialized_families_and_rebinds_input(self):
        saved_parent = dict(path='retained.dem', bytes=10, sha256='receiver')
        receiver = dict(saved_parent, path='rebuilt.dem')
        saved = dict(parent=saved_parent, origin=10, scopes=[], supported_families=[[42, 'CHEGrenade']])
        derived = dict(saved, supported_families=[(42, 'CHEGrenade')])
        expected = dict(plan={'path': 'plan.json'}, source_events=1, edited_selections=[{'label': 21}],
                        candidate=dict(path='retained-out.dem', bytes=4, sha256='output'))
        prepare = Mock(return_value=(derived, [{'event': 'plant'}]))
        with tempfile.TemporaryDirectory(dir=bridge.io.SCRATCH) as root:
            out = Path(root)/'selector'
            actual = dict(expected['candidate'], path=str(out/'candidate.dem'))
            with (patch.object(bridge, 'read_retained', return_value=saved),
                  patch.object(bridge, 'read_demo', return_value=b'original') as read,
                  patch.object(bridge.selectors, 'build', return_value=(b'demo', expected['edited_selections'], [])),
                  patch.object(bridge, 'pin_demo', return_value=actual),
                  patch.object(bridge.grouped, 'check_packet_changes') as check):
                output, proof = bridge.apply_selectors(receiver, expected, prepare, (), out)
            self.assertEqual(output, actual)
            self.assertEqual(proof['edited_selections'], 1)
            self.assertEqual((out/'candidate.dem').read_bytes(), b'demo')
            read.assert_called_once_with('rebuilt.dem')
            check.assert_called_once_with('rebuilt.dem', out/'candidate.dem', derived, expected['edited_selections'])

    def test_rifle_schedule_must_match_reviewed_bytes_before_writing(self):
        receiver = dict(path='input.dem', bytes=10, sha256='receiver')
        with tempfile.TemporaryDirectory(dir=bridge.io.SCRATCH) as root:
            out = Path(root)/'rifle'
            saved = dict(path='retained.json', bytes=12, sha256='schedule')
            relocated = dict(saved, path='regenerated.json', sha256='changed')
            with (patch.object(bridge, 'read_retained', return_value={'writes': []}),
                  self.assertRaisesRegex(ValueError, 'Exact regenerated rifle schedule')):
                bridge.apply_rifle(receiver, {'parent': receiver}, relocated, saved, out)
            self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()

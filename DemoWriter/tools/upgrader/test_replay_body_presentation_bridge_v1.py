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

    def test_rebuilt_body_path_is_consumed_and_retired_after_stock_check(self):
        source = dict(path='original.dem', bytes=15, sha256='source')
        retained = dict(path='prior-body.dem', bytes=20, sha256='body')
        body_ref = dict(path='current-body.json')
        plan = dict(body_plan={'path': 'body-plan.json'}, lineage={'path': 'lineage.json'})
        prior = dict(plan={'path': 'stock-plan.json'}, receiver=retained,
                     output=dict(path='prior-stock.dem', bytes=22, sha256='stock'),
                     native_proofs=[dict(path=f'native-{index}.json') for index in range(5)],
                     events=12, output_fields=24)
        body_plan = dict(schema=bridge.body.FULL_MATCH_SCHEMA)
        records = {'body-plan.json': body_plan, 'lineage.json': dict(steps=[dict(receipt={'path': 'stock.json'})],
                   rebuilt_body={'path': 'checked-timing.json'}),
                   'stock.json': prior, 'stock-plan.json': {'census': {'path': 'census.json'}}}
        out = Path('rebuilt')
        checkpoint = dict(retained, path=str(out/'body/body/candidate.dem'))
        published = dict(schema='current-body-checkpoint.v1', source=source, output=checkpoint, timing_regenerated=True,
                         body_publication={'path': 'fresh-publication.json'}, preserved_events=12)
        output = dict(prior['output'], path=str(out/'stock-inspect/candidate.dem'))
        stock_ref = dict(path='current-stock.json')
        stock = dict(source=source, receiver=checkpoint, output=output, events=12, output_fields=24)
        with (patch.object(bridge, 'read_retained', side_effect=lambda ref: records.get(ref['path'])),
              patch.object(bridge.body, 'replay', return_value=(Path(body_ref['path']), checkpoint)) as replay,
              patch.object(bridge.stock_inspect, 'main') as inspect,
              patch.object(bridge, 'document', side_effect=[(body_ref, published), (stock_ref, stock)]),
              patch.object(bridge, 'pin_demo', return_value=output),
              patch.object(bridge, 'retire') as remove):
            produced, receipts = bridge.rebuild_stock(source, plan, out, rebuild_timing=True)
        self.assertEqual(produced, output)
        self.assertEqual(receipts, dict(body=body_ref, stock_inspect=stock_ref))
        replay.assert_called_once_with(source, plan['body_plan'], body_plan, out/'body',
                                       checkpoint_only=True, rebuild_timing=True)
        args, = inspect.call_args.args
        self.assertEqual(args[args.index('--publication')+1], published['body_publication']['path'])
        remove.assert_called_once_with(Path(checkpoint['path']), out)


if __name__ == '__main__':
    unittest.main()

import unittest
from unittest.mock import patch

from . import replay_current_body_chain_v1 as chain


class FullMatchBodyReceipts(unittest.TestCase):
    def setUp(self):
        self.source = {'sha256': 'source'}
        schema_receiver = {'sha256': 'schema-receiver'}
        timing_receiver = {'sha256': 'timing-receiver'}
        mapped = {'sha256': 'model-mapped'}
        assets = {'sha256': 'assets-closed'}
        body = {'sha256': 'body-recipes'}
        self.plan = dict(schema=chain.FULL_MATCH_SCHEMA, timing='timing', timeline='timeline',
                         agent_repair='model', asset_closure='closure', skeletons='skeletons',
                         publication='publication', readback='readback', prediction_repair='plant-evidence')
        self.records = {
            'timing': dict(schema='source-built-timing-timeline-pilot.v1', source=self.source,
                           base=schema_receiver, output=timing_receiver, original_events_unchanged=True,
                           original_event_count=4, resident_written_fields_verified=24),
            'timeline': dict(source=self.source, receiver=schema_receiver, checkpoints=[0, 64],
                             source_events_exact=4),
            'model': dict(schema='legacy-agent-create-repair.v1', source=timing_receiver,
                          source_events=4, output=mapped),
            'closure': dict(schema='independent-current-format-asset-closure.v1', agent_models='model',
                            skeletons='skeletons', parent=mapped, output=assets,
                            checkpoints=[0, 64], original_events=4),
            'publication': dict(schema='published-current-body-timeline.v1', source=assets, candidate=body,
                                timeline='timeline', events_exact=4, join='join',
                                physical_checkpoint='physical', recipe_publications=124),
            'join': dict(schema='independent-current-body-receiver-join.v1', timeline_plan='timeline',
                         asset_closure='closure', receiver=assets, roles=124),
            'physical': dict(receiver=assets, recipes=[dict(status='translated', packet_role='ordinary'),
                                                      dict(status='translated', packet_role='checkpoint')]),
            'readback': dict(schema='audited-current-body-resident.v1', publication='publication',
                             candidate=body, frames_saved=0, checked_fields=153, exact_recipes=7,
                             categories=dict(weapon_edges=3, explicit_ordinary=1, explicit_checkpoint=1)),
        }

    def test_schema_receiver_can_precede_timing_and_model_remaps(self):
        with patch.object(chain, 'read_retained', side_effect=self.records.__getitem__):
            timing, model, closure, _, timeline, events = chain.checked_inputs(self.source, self.plan)
        self.assertEqual(events, 4)
        self.assertEqual(timing['base'], timeline['receiver'])
        self.assertEqual(model['output'], closure['parent'])

    def test_live_checkpoint_and_ordinary_copies_require_separate_readback(self):
        self.records['readback']['categories']['explicit_checkpoint'] = 0
        with patch.object(chain, 'read_retained', side_effect=self.records.__getitem__):
            with self.assertRaisesRegex(ValueError, 'checkpoint and weapon prediction evidence'):
                chain.checked_inputs(self.source, self.plan)

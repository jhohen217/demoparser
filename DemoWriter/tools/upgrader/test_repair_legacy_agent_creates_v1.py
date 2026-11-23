import unittest

from .repair_legacy_agent_creates_v1 import resource_id, schedule_model_writes


class LegacyAgentModelSchedule(unittest.TestCase):
    models = {'characters/models/tm_phoenix/model.vmdl': 'agents/models/tm_phoenix/model.vmdl',
              'characters/models/tm_balkan/model.vmdl': 'agents/models/tm_balkan/model.vmdl'}

    def row(self, tick, role, model):
        return dict(tick=tick, entity_id=31, class_id=41, serial=6, field_path=[12, 7],
                    warning_paths=[model], class_name='CCSPlayerPawn', field_name='CBodyComponent.m_hModel',
                    schema_type='CStrongHandle< InfoForResourceTypeCModel >', value=f'U64({resource_id(model)})',
                    record_kind=role)

    def test_schedules_existing_delta_separately_from_create_copies(self):
        first, second = self.models
        rows = [self.row(18, 'effective_create_snapshot', first), self.row(18, 'packet_write', first),
                self.row(27, 'packet_write', second)]
        creates, deltas = schedule_model_writes(rows, self.models)
        self.assertEqual(creates, {(18, 31, 41, 6, (12, 7)): self.models[first]})
        self.assertEqual(deltas, {(27, 31, 41, 6, (12, 7)): self.models[second]})

    def test_refuses_conflicting_same_label_create_and_delta(self):
        first, second = self.models
        rows = [self.row(18, 'effective_create_snapshot', first), self.row(18, 'packet_write', second)]
        with self.assertRaisesRegex(ValueError, 'Same-label agent model'):
            schedule_model_writes(rows, self.models)

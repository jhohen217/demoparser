import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from . import ground_reference_ancestry_v1 as ancestry


class ReferenceAncestryTests(unittest.TestCase):
    def fixture(self):
        def ref(path):
            return dict(path=path, bytes=1, sha256=path)
        def batch(name, starts):
            return dict(name=name, starts=starts, source=ref('source'), ground_history=ref('ground'))
        inherited = {k: 'same' for k in ancestry.INHERITED}
        original = dict(schema='source-sampled-seam-training-schedule.2000947.v1',
                        batches=[batch('original', list(range(50)))])
        root = dict(schema=ancestry.ROOT_SCHEMA, required_original_windows=50,
                    required_additional_windows=50, original_schedule=ref('original'),
                    batches=[batch('landing', list(range(100, 150)))], **inherited)
        yaw = dict(schema=ancestry.LEGACY_EXTENSION, required_original_windows=100,
                   required_additional_windows=10, preserved_schedule=ref('root'),
                   batches=[batch('yaw', list(range(200, 210)))], **inherited)
        pitch = dict(schema=ancestry.EXTENSION, required_original_windows=110,
                     required_additional_windows=10, preserved_schedule=ref('yaw'),
                     source_selection=ref('selection'), batches=[batch('pitch', list(range(300, 310)))],
                     **inherited)
        selection = dict(complete=True, preserved_schedule=ref('yaw'), preserved_training_windows=110,
                         required_windows=10, selected_windows=10, selected=[{} for _ in range(10)],
                         source_only=True, native_pose_outputs_used=False,
                         producer=ancestry.io.pin(Path(ancestry.__file__).with_name('select_normal_axis_reference_sources_v1.py')))
        docs = dict(original=original, root=root, yaw=yaw, selection=selection)
        training = [dict(name=b['name'], starts=b['starts'], reference_kind='genuine',
                         reference_recording=b['source'], ground_history=b['ground_history'])
                    for b in [*original['batches'], *root['batches'], *yaw['batches'], *pitch['batches']]]
        def document(path):
            return ref(path), docs[path]
        return pitch, training, docs, document, ref

    def test_all120_windows_validate_without_changing_ancestors(self):
        scope, training, docs, document, _ = self.fixture()
        before = copy.deepcopy((scope, training, docs))
        with patch.object(ancestry.io, 'document', side_effect=document):
            self.assertEqual(ancestry.total_windows(scope), 120)
            ancestry.validate_schedule(scope, training)
        self.assertEqual((scope, training, docs), before)

    def test_dropping_any_ancestor_or_appended_window_refuses(self):
        scope, training, _, document, _ = self.fixture()
        with patch.object(ancestry.io, 'document', side_effect=document):
            for index in range(len(training)):
                changed = copy.deepcopy(training)
                changed[index]['starts'] = changed[index]['starts'][1:]
                with self.assertRaises(ValueError):
                    ancestry.validate_schedule(scope, changed)

    def test_threshold_changes_cycles_and_undeclared_entries_refuse(self):
        scope, training, docs, document, ref = self.fixture()
        with patch.object(ancestry.io, 'document', side_effect=document):
            changed = dict(scope, clock_policy='changed')
            with self.assertRaises(ValueError):
                ancestry.chain(changed)
            with self.assertRaises(ValueError):
                ancestry.validate_schedule(scope, training+[training[-1]])
            docs['yaw']['preserved_schedule'] = ref('yaw')
            with self.assertRaises(ValueError):
                ancestry.chain(scope)

    def test_another_append_derives_its_total_and_preserves_all120(self):
        scope, training, docs, document, ref = self.fixture()
        docs['pitch'] = scope
        docs['selection2'] = dict(docs['selection'], preserved_schedule=ref('pitch'),
                                  preserved_training_windows=120)
        next_scope = dict(scope, preserved_schedule=ref('pitch'), required_original_windows=120,
                          source_selection=ref('selection2'),
                          batches=[dict(scope['batches'][0], name='pitch2', starts=list(range(400, 410)))])
        entries = training+[dict(training[-1], name='pitch2', starts=list(range(400, 410)))]
        with patch.object(ancestry.io, 'document', side_effect=document):
            self.assertEqual(ancestry.total_windows(next_scope), 130)
            ancestry.validate_schedule(next_scope, entries)


if __name__ == '__main__':
    unittest.main()

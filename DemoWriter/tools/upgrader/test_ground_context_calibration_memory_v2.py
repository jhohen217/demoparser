"""Prove bounded report retention preserves original numerical/partition checks."""
import ast
from pathlib import Path
import unittest
from unittest.mock import patch

from .component_seam_dataset_v2 import complete_partitions


def partition_only(native):
    return dict(observation_projection=native.get('observation_projection'))


class CalibrationRetentionTests(unittest.TestCase):
    def test_only_post_validation_report_retention_changes(self):
        root = Path(__file__).parent
        old = ast.parse((root/'ground_context_seam_policy_v1.py').read_text())
        new = ast.parse((root/'ground_context_seam_policy_v2.py').read_text())
        changed = 0
        for node in ast.walk(new):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == 'natives'
                    and node.func.attr == 'append'):
                self.assertEqual(ast.dump(node.args[0], include_attributes=False),
                    ast.dump(ast.parse("dict(observation_projection=native.get('observation_projection'))", mode='eval').body,
                             include_attributes=False))
                node.args = [ast.Name(id='native', ctx=ast.Load())]
                changed += 1
        self.assertEqual(changed, 1)
        self.assertEqual(ast.dump(new, include_attributes=False), ast.dump(old, include_attributes=False))

    def test_unpartitioned_and_complete_partitioned_inputs_are_equivalent(self):
        values = [dict(running_windows=['full validated data']),
                  dict(observation_projection=dict(manifest_path='manifest', indices=[0, 1])),
                  dict(observation_projection=dict(manifest_path='manifest', indices=[2, 3]))]
        with patch('tools.upgrader.component_seam_dataset_v2.io.document',
                   return_value=({}, dict(windows=[0, 1, 2, 3]))):
            complete_partitions(values)
            complete_partitions([partition_only(v) for v in values])

    def test_omissions_and_duplicates_still_refuse(self):
        for indices in ([0, 1, 2], [0, 1, 2, 2, 3]):
            values = [dict(observation_projection=dict(manifest_path='manifest', indices=indices))]
            with patch('tools.upgrader.component_seam_dataset_v2.io.document',
                       return_value=({}, dict(windows=[0, 1, 2, 3]))):
                for retained in (values, [partition_only(v) for v in values]):
                    with self.assertRaises(ValueError):
                        complete_partitions(retained)


if __name__ == '__main__':
    unittest.main()

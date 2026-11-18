"""Keep the physical root basis for procedural-only geometry diagnostics."""
from .readonly_procedural_eye_2000946_v1 import ProceduralEyeReader as CacheReader
from ..readonly_pose_metrics_v1 import unit, conjugate, rotate


class ProceduralEyeReader(CacheReader):
    def _procedural_eye(self, actor):
        result = super()._procedural_eye(actor)
        root = actor['pawn']['records'][0]
        inverse = conjugate(unit(root[4:8]))
        expected = result['geometry']['expected_world_target']
        result.update(physical_root_raw8f=root,
                      predicted_root_relative_target=rotate(inverse, [expected[i]-root[i] for i in range(3)]),
                      observed_root_relative_target=rotate(inverse, [result['target_position'][i]-root[i] for i in range(3)]),
                      parent_and_root_are_observed_bones=True, source_pose_accuracy_qualified=False)
        return result

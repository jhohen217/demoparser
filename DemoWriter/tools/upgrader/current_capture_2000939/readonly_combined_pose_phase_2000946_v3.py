"""Retain each sampled rig's names/parents without requiring a paused pose."""
from .readonly_combined_pose_phase_2000946_v2 import CombinedReader as BracketReader, PROFILES


class CombinedReader(BracketReader):
    def _body_history(self, actor):
        result = super()._body_history(actor)
        result['physical_rig_metadata'] = {name:actor['pawn'][name]
            for name in ('model_name','names','parents','bone_order_sha256')}
        return result

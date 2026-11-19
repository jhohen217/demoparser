"""Retain the exact scene selector responsible for a refused observation."""
from .readonly_combined_pose_phase_2000946_v4 import CombinedReader as PreviousReader, PROFILES
from ..readonly_scene_metadata_v1 import pointer, read


class CombinedReader(PreviousReader):
    def _scene_history(self, actor):
        try:
            return super()._scene_history(actor)
        except ValueError as error:
            if str(error) != 'Observed history selector is outside the bound interpolation phases':
                raise
            variable = pointer(self, actor['pawn']['scene']+self.scene_history_profile['interpolator_in_scene'])
            raw = read(self, variable+0x12, 1)[0]
            signed = raw & 7
            if signed & 4:
                signed -= 8
            raise ValueError(f'Unmodelled scene selector: raw={raw:#04x} signed={signed}; observation refused') from error

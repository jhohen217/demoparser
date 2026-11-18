"""Retain the existing paired global clock alongside unchanged pose metrics.

No new address, native function or engine field is accessed. The frozen common
host preserves graph_fields in each compact row, so the reserved metadata key
_observation_clock is an observer annotation, never a native graph member.
Global clock time is not asserted to be the bone evaluation timestamp.
"""
import math

from .readonly_pose_2000946_v1 import OwnedReader
from ..current_capture_2000938 import destination_dockcase_v1 as io


def annotated(actor):
    before=actor['raw_clock'];after=actor['after_clock']
    keys=('pointer','frame_candidate','tick_candidate','time_candidate')
    io.require(all(before[k]==after[k]for k in keys),'Observation clock changed across paired reads')
    io.require(type(before['time_candidate'])in (int,float)and math.isfinite(before['time_candidate']),
               'Finite observed global clock required')
    io.require('_observation_clock'not in actor['graph_fields'],'Observer clock metadata key collision')
    # Copy both containers; the parent's cached actor and native graph fields
    # remain untouched. This metadata is deliberately not used to label poses.
    return dict(actor,graph_fields=dict(actor['graph_fields'],_observation_clock=dict(
        schema='paired-observation-global-clock.2000946.v1',before=dict(before),after=dict(after),
        native_graph_member=False,bone_evaluation_timestamp_qualified=False)))


class ClockedReader(OwnedReader):
    def actor(self,*args,**kwargs):
        return annotated(super().actor(*args,**kwargs))

    def fast_actor(self,*args,**kwargs):
        return annotated(super().fast_actor(*args,**kwargs))

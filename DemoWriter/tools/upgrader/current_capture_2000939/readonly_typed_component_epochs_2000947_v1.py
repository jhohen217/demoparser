"""Bind raw component observations to the loaded float32 schema type proof."""
from .readonly_component_epochs_2000947_v1 import ComponentEpochReader
from .qualify_simulation_primitive_types_2000947_v1 import inspect_types
from ..current_capture_2000938 import destination_dockcase_v1 as io


class TypedComponentReader(ComponentEpochReader):
    def __init__(self,process,*,proof_path):
        super().__init__(process)
        try:
            self.primitive_proof,self.primitive_info=inspect_types(self,proof_path)
        except BaseException:
            self.close();raise

    def _recipe_bracket(self,first):
        actor=super()._recipe_bracket(first)
        io.require('_simulation_time_primitive'not in actor['graph_fields'],'Typed primitive annotation collision')
        return dict(actor,graph_fields=dict(actor['graph_fields'],_simulation_time_primitive=dict(
            schema='loaded-simulation-time-primitive-binding.2000947.v1',native_graph_member=False,
            proof=self.primitive_proof,type_name='float32',read_width_bytes=4,
            primitive_representation_qualified=True,bone_evaluation_timestamp_qualified=False)))

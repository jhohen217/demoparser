"""Reuse the complete model census with separately verified 2000948 witnesses."""

from pathlib import Path
from types import FunctionType

from ..current_capture_2000938 import destination_dockcase_v1 as io
from . import readonly_scene_binding_census_2000947_v1 as original
from . import readonly_scene_binding_census_2000947_v2 as previous
from .readonly_pose_2000948_v1 import CHUNKS, OwnedReader
from .readonly_scene_owner_2000948_v1 import object_rtti, scene_owner


PROFILE = Path(__file__).parents[1]/'profiles/scene_resource_bindings_2000948.json'
PROFILE_SHA = 'AAED51711A5FD8C6EED11E8521DD68AB0DBA9A1EF3F8DBBD8B0077C12E3BCE18'

io.require(io.pin(original.__file__)['sha256'] == previous.ORIGINAL_SHA
           and io.pin(previous.__file__)['sha256'] == '22FF1497B0D547AA1401D544E7590DD7C3039D706EDE811721101D5AF322C794',
           'Frozen census implementation changed')

_resource_system = FunctionType(original.resource_system.__code__, dict(
    original.resource_system.__globals__, PROFILE=PROFILE, PROFILE_SHA=PROFILE_SHA))
_scene_census = FunctionType(previous._census.__code__, dict(
    previous._census.__globals__, CHUNKS=CHUNKS, resource_system=_resource_system,
    object_rtti=object_rtti, scene_owner=scene_owner))


class CensusReader(OwnedReader):
    def scene_census(self):
        result = _scene_census(self)
        result['plain_scene_profiles'] = dict(getattr(self, '_census_plain_scene_profiles', {}))
        return result

    def owned_model_inventory(self, actors):
        inventory = super().owned_model_inventory(actors)
        inventory['all_scene_binding_census'] = self.scene_census()
        return inventory

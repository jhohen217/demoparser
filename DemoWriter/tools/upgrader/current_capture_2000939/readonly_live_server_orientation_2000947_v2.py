"""Retain exact RTTI identities while avoiding repeated ASCII reads per sample."""
from .readonly_live_server_orientation_2000947_v1 import OwnedReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import pointer


class OwnedReader(PreviousReader):
    def _server_kind(self,entity,expected):
        cache=getattr(self,'_server_primary_types',None)
        if cache is None:self._server_primary_types={};cache=self._server_primary_types
        if expected in cache:
            value=pointer(self,entity);io.require(value==cache[expected],'Server primary class changed after RTTI binding');return value
        value=super()._server_kind(entity,expected);cache[expected]=value;return value

"""Observe enabled probe volumes and their bound textures without rendering."""

from pathlib import Path
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port.prove_light_probe_bindings_2000948_v1 import COMMON, GRID, VOLUMES
from ..readonly_scene_metadata_v1 import number, pointer, read, string
from .readonly_scene_binding_census_2000948_v1 import CensusReader
from .readonly_scene_owner_2000948_v1 import CLIENT_SHA, scene_owner


PROFILE = Path(__file__).parents[1]/'profiles/light_probe_bindings_2000948.json'
BY_RTTI = {f'.?AV{name}@@': name for name in VOLUMES}


def texture_binding(reader, address, resources):
    if not address:
        return dict(status='unset')
    io.require(0x10000 <= address <= 0x7fffffffffff-32 and address % 8 == 0,
               'Bounded texture binding pointer required')
    raw = read(reader, address, 32)
    data, name_info, identity = struct.unpack_from('<QQQ', raw)
    flags = struct.unpack_from('<H', raw, 24)[0]
    index = struct.unpack_from('<b', raw, 28)[0]
    row = dict(resource_id=f'0x{identity:016X}', flags=flags, type_index=index)
    if flags & 0x140:
        row['status'] = 'anonymous_or_error'
    elif index < 0 or not name_info:
        row['status'] = 'unnamed'
    else:
        table = resources['system']+resources['type_table_offset']
        tag = number(reader, table+index*resources['type_record_size'], 'Q')
        row['type_tag'] = f'0x{tag:016X}'
        name = string(reader, pointer(reader, name_info, 1), 511)
        row['name'] = name
        if tag != int.from_bytes(b'vtex\0\0\0\0', 'little') or not name.endswith(('.vtex', '.vtex_c')):
            row['status'] = 'unexpected_type'
        else:
            row['status'] = 'bound' if data else 'unloaded'
    io.require(read(reader, address, 32) == raw, 'Texture binding changed during read')
    return row


class LightProbeReader(CensusReader):
    def probe_fields(self):
        if hasattr(self, '_light_probe_fields'):
            return self._light_probe_fields
        ref, profile = io.document(PROFILE)
        io.require(profile['schema'] == 'native-light-probe-binding-layout.2000948.v1'
                   and profile['client']['sha256'] == CLIENT_SHA == self.modules['client.dll']['sha256']
                   and set(profile['classes']) == set(VOLUMES), 'Exact loaded light-probe schema required')
        self.schemas.update(profile['classes'])
        fields = {cls: {name: self.field(cls, name) for name in textures + COMMON}
                  for cls, textures in VOLUMES.items()}
        self._light_probe_fields = ref, fields
        return self._light_probe_fields

    def owned_model_inventory(self, actors):
        inventory = super().owned_model_inventory(actors)
        census = inventory.pop('all_scene_binding_census')
        io.require(not any(row['stage'] == 'entity' for row in census['refusals']),
                   'Incomplete native entity census')
        profile, schema = self.probe_fields()
        volumes = []
        for entity in census['base_entity_roots']:
            rtti = census['class_profiles'][entity['class_vtable']]
            cls = BY_RTTI.get(rtti['type_name'])
            if cls is None:
                continue
            address = entity['entity']
            owner = scene_owner(self, address)
            io.require(owner['full_handle'] == entity['full_handle'] and owner['rtti']['type_name'] == rtti['type_name'],
                       'Native light-probe volume generation changed')
            offsets = schema[cls]
            textures = {field: texture_binding(self, number(self, address+offsets[field], 'Q'), census['resource_system'])
                        for field in VOLUMES[cls]}
            geometry = {field: number(self, address+offsets[field], 'i')
                        for field in (*GRID, 'm_Entity_nHandshake')}
            for field in ('m_Entity_vBoxMins', 'm_Entity_vBoxMaxs'):
                geometry[field] = list(struct.unpack('<3f', read(self, address+offsets[field], 12)))
            enabled = number(self, address+offsets['m_Entity_bEnabled'], 'B')
            io.require(enabled in (0, 1) and scene_owner(self, address) == owner,
                       'Invalid or unstable light-probe volume')
            volumes.append(dict(index=entity['index'], class_name=cls, enabled=enabled, geometry=geometry,
                                textures=textures))
        io.require(volumes, 'No live light-probe volumes observed')
        inventory['light_probe_census'] = dict(profile=profile, entities_examined=census['entity_records_examined'],
                                               volumes=volumes)
        return inventory

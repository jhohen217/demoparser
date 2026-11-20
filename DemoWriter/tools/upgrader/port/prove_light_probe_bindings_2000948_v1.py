"""Locate the named fields of both light-probe volume classes on 2000948."""

import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_capture_2000939.readonly_scene_owner_2000948_v1 import CLIENT_SHA


TEXTURES = tuple('m_Entity_hLightProbe' + suffix for suffix in (
    'Texture_AmbientCube', 'Texture_SDF', 'Texture_SH2_DC', 'Texture_SH2_L1',
    'DirectLightIndicesTexture', 'DirectLightScalarsTexture', 'DirectLightShadowsTexture',
))
GRID = tuple('m_Entity_nLightProbe' + kind + axis for kind in ('Size', 'Atlas') for axis in 'XYZ')
VOLUMES = {
    'C_EnvLightProbeVolume': TEXTURES,
    'C_EnvCombinedLightProbeVolume': TEXTURES + ('m_Entity_hCubemapTexture',),
}
COMMON = GRID + ('m_Entity_nHandshake', 'm_Entity_bEnabled', 'm_Entity_vBoxMins', 'm_Entity_vBoxMaxs')


def build():
    from .port_client_static import Image, schema_named

    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == CLIENT_SHA, 'Exact 2000948 client required')
    image = Image(client['path'], CLIENT_SHA)
    classes = {}
    for name, textures in VOLUMES.items():
        schema = schema_named(image, name)
        required = set(textures + COMMON)
        rows = [row for row in schema['fields'] if row['name'] in required]
        io.require(len(rows) == len(required) and {row['name'] for row in rows} == required,
                   'Complete unique light-probe fields required')
        classes[name] = dict(schema, fields=rows)
    io.require(io.pin(client['path']) == client, 'Installed client changed')
    return dict(schema='native-light-probe-binding-layout.2000948.v1', client=client, classes=classes)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/light_probe_bindings_2000948.json'
    with out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

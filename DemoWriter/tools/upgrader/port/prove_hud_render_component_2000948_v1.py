"""Derive the schema and RTTI witnesses for read-only HUD render-component probes."""

import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_capture_2000939.readonly_scene_owner_2000948_v1 import CLIENT_SHA
from .port_client_static import Image, Porter, schema_named


FIELDS = {
    'C_BaseEntity': ('m_pRenderComponent',),
    'CRenderComponent': ('m_bIsRenderingWithViewModels', 'm_bEnableRendering',
                         'm_bInterpolationReadyToDraw'),
}
TYPE_NAME = '.?AVCRenderComponent@@'


def build():
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == CLIENT_SHA, 'Exact 2000948 client required')
    image = Image(client['path'], CLIENT_SHA)
    classes = {}
    for cls, names in FIELDS.items():
        schema = schema_named(image, cls)
        fields = [field for field in schema['fields'] if field['name'] in names]
        io.require(len(fields) == len(names) and {row['name'] for row in fields} == set(names),
                   'Complete unique render fields required')
        classes[cls] = dict(schema, fields=fields)
    vtable, = Porter(image, image).rtti_find(image, 'vtable', TYPE_NAME, 0, 0)
    io.require(io.pin(client['path']) == client, 'Installed client changed')
    return dict(schema='native-hud-render-component.2000948.v1', client=client, classes=classes,
                type_name=TYPE_NAME, primary_vtable_rva=vtable)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/hud_render_component_2000948.json'
    with out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

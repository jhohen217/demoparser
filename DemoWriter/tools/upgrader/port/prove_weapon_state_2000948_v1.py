"""Bind the current client class and loaded record offsets for weapon timing."""

import json
from pathlib import Path

from .port_client_static import Image, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_capture_2000939.readonly_weapon_state_2000943_v1 import FORMATS


def build():
    root = Path(__file__).parents[1]/'profiles'
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1',
               'Exact current client required')
    old_ref, old = io.document(root/'weapon_native_state_2000943.json')
    image = Image(client['path'], client['sha256'])
    cls = schema_named(image, 'C_CSWeaponBase')
    fields = [field for field in cls['fields'] if field['name'] in FORMATS]
    expected = {field['name']: field['offset'] for field in old['fields']}
    io.require(set(expected) == set(FORMATS) and len(fields) == len(FORMATS)
               and {field['name']: field['offset'] for field in fields} == expected
               and io.pin(image.path) == client, 'Weapon state layout changed')
    return dict(cls, fields=fields, schema='native-weapon-state-schema.2000948.v1',
                producer=io.pin(__file__), previous_profile=old_ref, client=client, class_name='C_CSWeaponBase')


if __name__ == '__main__':
    output = Path(__file__).parents[1]/'profiles/weapon_native_state_2000948.json'
    result = build()
    with output.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(output)))

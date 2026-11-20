"""Extract the named HUD model handle fields from the installed client."""

import json

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_capture_2000939.readonly_scene_owner_2000948_v1 import CLIENT_SHA
from .port_client_static import Image, schema_named


HUD_FIELDS = {'C_CSPlayerPawn': 'm_hHudModelArms', 'C_EconEntity': 'm_hViewmodelAttachment'}


def build():
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == CLIENT_SHA, 'Exact 2000948 client required')
    image = Image(client['path'], CLIENT_SHA)
    classes = {}
    for name, field_name in HUD_FIELDS.items():
        cls = schema_named(image, name)
        fields = [field for field in cls['fields'] if field['name'] == field_name]
        io.require(len(fields) == 1, 'Unique HUD model handle field required: '+name)
        classes[name] = dict(cls, fields=fields)
    io.require(io.pin(image.path) == client, 'Client changed during static proof')
    return dict(schema='native-hud-model-handle-fields.2000948.v1',
                client_sha256=CLIENT_SHA, classes=classes)


if __name__ == '__main__':
    print(json.dumps(build(), indent=2))

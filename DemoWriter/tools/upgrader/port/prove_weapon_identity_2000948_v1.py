"""Rederive current named economy/item fields for a fresh genuine recording."""
import json
from pathlib import Path

from .port_client_static import Image, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256']=='07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1','Exact current client required')
    previous,old=io.document(Path(__file__).parents[1]/'profiles/weapon_identity_2000947.json')
    image=Image(client['path'],client['sha256'])
    classes={}
    for name,prior in old['classes'].items():
        current=schema_named(image,name)
        names={field['name']:field['offset'] for field in prior['fields']}
        selected=[field for field in current['fields'] if field['name'] in names]
        io.require({field['name']:field['offset'] for field in selected}==names,'Named economy identity field changed: '+name)
        classes[name]=dict(current,fields=selected)
    io.require(io.pin(image.path)==client,'Current module changed during proof')
    return dict(schema='native-weapon-identity-schema.2000948.v1',producer=io.pin(__file__),
                previous_profile=previous,client=client,classes=classes,native_execution=False,capture_admitted=False)


if __name__=='__main__':
    out=Path(__file__).parents[1]/'profiles/weapon_identity_2000948.json'
    with out.open('x',encoding='utf8',newline='') as f:json.dump(build(),f,indent=2);f.write('\n')
    print(json.dumps(io.pin(out)))

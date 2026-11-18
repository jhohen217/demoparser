"""Recreate current schema-backed item identity metadata without a native process."""
import ast
import json
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
from .readonly_weapon_identity_2000945_v1 import REQUIRED


def create(path,text):
    if path.exists():
        io.require(path.read_bytes()==text.encode('utf8'),'Existing generated source/profile differs')
    else:
        with path.open('x',encoding='utf8',newline='')as stream:stream.write(text)


def main():
    root=Path(__file__).parent;profiles=root.parent/'profiles'
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256']=='39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D',
        'Exact current client required')
    previous,old=io.document(profiles/'weapon_identity_2000945.json')
    io.require(old['client']['sha256']=='47F5FE52F555B4E8A928740B9FB5CE6AB32BDA9E3A960494A5E39903311AE13C',
        'Expected historical identity profile required')
    image=static.Image(client['path'],client['sha256']);classes={};proofs=[]
    for name,names in REQUIRED.items():
        row=static.schema_named(image,name);row['fields']=[f for f in row['fields']if f['name']in names]
        fields={f['name']:f['offset']for f in row['fields']}
        io.require(set(fields)==names and fields=={f['name']:f['offset']for f in old['classes'][name]['fields']},
            'Changed identity layout requires implementation')
        classes[name]=row;proofs.extend(dict(cls=name,**f)for f in row['fields'])
    target=profiles/'weapon_identity_2000946.json'
    create(target,json.dumps(dict(schema='native-weapon-identity-schema.2000946.v1',client=client,classes=classes),indent=2)+'\n')
    source=root/'readonly_weapon_identity_2000945_v1.py';source_ref=io.pin(source)
    text=source.read_text(encoding='utf8').replace('2000945','2000946');ast.parse(text)
    helper=root/'readonly_weapon_identity_2000946_v1.py';create(helper,text)
    io.require(io.pin(client['path'])==client and io.pin(source)==source_ref,'Static source changed')
    result=dict(schema='weapon-identity-static-adaptation.2000946.v1',producer=io.pin(__file__),
        client=client,previous_profile=previous,parent_source=source_ref,field_proofs=proofs,
        outputs=[io.pin(target),io.pin(helper)],native_execution=False,native_identity_qualified=False)
    out=io.SCRATCH/'weapon-identity-static-adaptation-2000946-v1.json'
    create(out,json.dumps(result,indent=2)+'\n');print(io.pin(out))


if __name__=='__main__':main()

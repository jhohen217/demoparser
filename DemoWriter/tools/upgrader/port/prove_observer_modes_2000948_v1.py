"""Rederive named observer enum records and fields in the current client."""
import json
from pathlib import Path
import struct

from .port_client_static import Image, Porter, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1', 'Exact target client required')
    image = Image(client['path'], client['sha256'])
    old_ref, old = io.document(Path(__file__).parents[1]/'profiles/observer_modes_2000947.json')
    porter, entries = Porter(image, image), []
    for previous in old['entries']:
        needle = previous['name'].encode('ascii')+b'\0'
        offsets, at = [], 0
        while True:
            at = image.blob.find(needle, at)
            if at < 0:
                break
            offsets.append(image.pe.get_rva_from_offset(at))
            at += len(needle)
        candidates = []
        for name_rva in offsets:
            for record in porter.old_abs_refs(name_rva):
                if struct.unpack('<q', image.read(record+8, 8))[0] == previous['value']:
                    candidates.append((name_rva, record))
        io.require(len(candidates) == 1, 'Unique named enum record required: '+previous['name'])
        name_rva, record = candidates[0]
        entries.append(dict(name=previous['name'], value=previous['value'], name_rva=hex(name_rva), record_rva=hex(record)))
    fields = schema_named(image, 'CPlayer_ObserverServices')['fields']
    chosen = [next(row for row in fields if row['name'] == old['name']) for old in old['observer_fields']]
    io.require([r['offset'] for r in chosen] == [r['offset'] for r in old['observer_fields']], 'Named camera field offsets changed')
    io.require(io.pin(image.path) == client, 'Client changed during static proof')
    return dict(schema='native-observer-modes.2000948.v1', producer=io.pin(__file__),
                previous_profile=old_ref, client=client, entries=entries, observer_fields=chosen,
                native_execution=False, capture_admitted=False)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/observer_modes_2000948.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

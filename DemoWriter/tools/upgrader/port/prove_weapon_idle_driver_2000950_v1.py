"""Verify the installed weapon idle driver against the reviewed 2000948 windows."""

import hashlib
import json
from pathlib import Path
import struct

from capstone import Cs, CS_ARCH_X86, CS_MODE_64

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .port_client_static import Image, Porter
from .prove_weapon_idle_driver_2000948_v1 import CONSTANTS, rip_target, signature


CLIENT_SHA = 'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493'
PRIOR_SHA = '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1'
PROFILES = Path(__file__).parents[1]/'profiles'
SCHEMA = 'weapon-idle-driver-static.2000950.v1'


def build():
    reference, old = io.document(PROFILES/'weapon_idle_driver_2000948.json')
    io.require(old['client']['sha256'] == old['profile']['client']['sha256'] == PRIOR_SHA,
               'Reviewed 2000948 driver reference required')
    old_client = io.pin(io.SCRATCH/'current-runtime-static-inputs-2000948-v1/client_07103341bc9e0ae2.dll')
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    earlier, installed = Image(old_client['path'], PRIOR_SHA), Image(client['path'], CLIENT_SHA)
    porter = Porter(earlier, installed)
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    windows, constants, parameters = {}, {}, {}
    for name, window in old['windows'].items():
        start = int(window['start_rva'], 16)
        size = window['bytes']
        old_code, mask = porter.signature(start, start+size, None)
        io.require(len(old_code) == size and hashlib.sha256(old_code).hexdigest().upper() == window['sha256'],
                   f'Previous reviewed bytes changed: {name}')
        matches = porter.sig_hits(old_code, mask, pdata_only=False)
        io.require(len(matches) == 1, f'Unique installed driver window required: {name}')
        [address] = matches
        raw = installed.read(address, size)
        rows = list(decoder.disasm_lite(raw, address))
        io.require(len(rows) == window['instructions'] and
                   [signature(row, address) for row in rows] ==
                   [signature(row, start) for row in decoder.disasm_lite(old_code, start)],
                   f'Installed driver instructions or relative branches changed: {name}')
        windows[name] = dict(start_rva=hex(address), prior_start_rva=hex(start), bytes=size,
                             sha256=hashlib.sha256(raw).hexdigest().upper(), instructions=len(rows))
        index = {row[0]: row for row in rows}
        if name == 'parameter_registration':
            for old_rva, parameter in ((0x8f8d5e, 'action_reset'), (0x8f8ead, 'idle_variation')):
                target = rip_target(index[address+old_rva-start])
                io.require(installed.cstr(target) == parameter, 'Installed graph parameter name changed')
                parameters[parameter] = hex(target)
        for key, (section, old_rva, operation) in CONSTANTS.items():
            if name == section:
                row = index[address+old_rva-start]
                target = rip_target(row)
                number, = struct.unpack('<f', installed.read(target, 4))
                io.require(row[2] == operation and number == old['profile'][key], f'Installed constant changed: {key}')
                constants[key] = dict(instruction_rva=hex(row[0]), data_rva=hex(target), value=number)
    io.require(all(io.pin(ref['path']) == ref for ref in (old_client, client, reference)), 'Driver input changed')
    return dict(schema=SCHEMA, client=client, reference=reference, reference_client=old_client,
                windows=windows, constants=constants, parameters=parameters, profile=old['profile'] | {'client':client})


if __name__ == '__main__':
    result = build()
    out = PROFILES/'weapon_idle_driver_2000950.json'
    with out.open('x', encoding='utf8') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

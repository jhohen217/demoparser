"""Compare the current weapon idle driver with its retained 2000943 disassembly."""

import hashlib
import json
from pathlib import Path
import re
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_capture_2000939.readonly_scene_owner_2000948_v1 import CLIENT_SHA
from ..weapon_idle_driver_2000943_v1 import CLIENT_SHA as PRIOR_SHA
from .port_client_static import Image


REFERENCE = io.SCRATCH/'weapon-idle-driver-static-2000943-v1/driver.json'
REFERENCE_SHA = '90B0279F52A6B05CD85812E6289746BD34F99D7B6B007D425483DED33F8CC40F'
STARTS = dict(parameter_registration=0x8f8d3d, event_and_idle_update=0x90d190,
              timestamp_seed=0x90e592, state_change_guard=0x90e974,
              idle_state_entry=0x90ea5c, entity_index_lookup=0x15db940)
CONSTANTS = {
    'minimum_idle_seconds': ('event_and_idle_update', 0x90d518, 'comiss'),
    'variation_increment': ('event_and_idle_update', 0x90d568, 'addss'),
    'timestamp_rate': ('timestamp_seed', 0x90e5a9, 'mulss'),
    'timestamp_rounding': ('timestamp_seed', 0x90e5b4, 'addss'),
}


def signature(row, start):
    address, size, mnemonic, operands = row
    if re.fullmatch(r'0x[0-9a-f]+', operands):
        if mnemonic.startswith('j'):
            operands = int(operands, 16) - start
        elif mnemonic == 'call':
            operands = 'relative call'
    if isinstance(operands, str):
        operands = re.sub(r'rip [+-] 0x[0-9a-f]+', 'rip relative', operands)
    return address-start, size, mnemonic, operands


def rip_target(row):
    address, size, _, operands = row
    displacement = re.search(r'rip ([+-] 0x[0-9a-f]+)\]', operands)
    io.require(displacement is not None, 'Expected RIP-relative operand')
    return address + size + int(displacement[1].replace(' ', ''), 16)


def build():
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64

    old_ref, old = io.document(REFERENCE)
    io.require(old_ref['sha256'] == REFERENCE_SHA and old['profile']['client']['sha256'] == PRIOR_SHA,
               'Exact historical idle-driver witness required')
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    image = Image(client['path'], CLIENT_SHA)
    constants = {}
    windows = {}
    for name, start in STARTS.items():
        prior = old['instruction_windows'][name]
        old_start, old_end = (int(prior[k], 16) for k in ('start_rva', 'end_rva'))
        raw = image.read(start, old_end-old_start)
        current = list(decoder.disasm_lite(raw, start))
        old_rows = [(int(r['rva'], 16), r['bytes'], r['mnemonic'], r['operands']) for r in prior['instructions']]
        old_shape = [signature(row, old_start) for row in old_rows]
        io.require([signature(row, start) for row in current] == old_shape,
                   'Weapon idle-driver instructions differ: '+name)
        windows[name] = dict(start_rva=hex(start), prior_start_rva=hex(old_start), bytes=len(raw),
                             sha256=hashlib.sha256(raw).hexdigest().upper(), instructions=len(current))
        index = {row[0]: row for row in current}
        if name == 'parameter_registration':
            for address, parameter in ((0x8f8d5e, 'action_reset'), (0x8f8ead, 'idle_variation')):
                io.require(image.cstr(rip_target(index[address])) == parameter,
                           'Exact installed graph parameter registration required')
        for key, (section, address, mnemonic) in CONSTANTS.items():
            if section != name:
                continue
            row = index[address]
            io.require(row[2] == mnemonic, 'Constant instruction differs: '+key)
            target = rip_target(row)
            number, = struct.unpack('<f', image.read(target, 4))
            io.require(number == old['profile'][key], 'Current driver constant differs: '+key)
            constants[key] = dict(instruction_rva=hex(address), data_rva=hex(target), value=number)
    io.require(io.pin(client['path']) == client, 'Installed client changed')
    profile = dict(old['profile'], client=client)
    return dict(schema='weapon-idle-driver-static.2000948.v1', client=client, reference=old_ref,
                windows=windows, constants=constants, profile=profile,
                comparison='Instruction sizes, operands and relative jump targets, masking RIP displacements and direct call targets.')


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/weapon_idle_driver_2000948.json'
    with out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

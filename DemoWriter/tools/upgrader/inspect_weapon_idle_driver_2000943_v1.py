"""Retain bounded static evidence for the current weapon idle driver."""
import argparse
import hashlib
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .weapon_idle_driver_2000943_v1 import driver_profile,RANGES


def main(argv=None):
    import capstone
    import pefile
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv);fresh_directory(args.out)
    profile=driver_profile();pe=pefile.PE(profile['client']['path'],fast_load=True)
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);windows={}
    for name,(first,end) in {**RANGES,'entity_index_lookup':(0x15d89e0,0x15d8ae4)}.items():
        raw=pe.get_data(first,end-first)
        windows[name]=dict(start_rva=hex(first),end_rva=hex(end),sha256=hashlib.sha256(raw).hexdigest().upper(),
            instructions=[dict(rva=hex(a),bytes=n,mnemonic=m,operands=o)
                          for a,n,m,o in decoder.disasm_lite(raw,first)])
    io.require(io.pin(profile['client']['path'])==profile['client'],'Client changed during static audit')
    pe.close()
    result=dict(schema='weapon-idle-driver-static.2000943.v1',producer=io.pin(__file__),
        implementation=io.pin(Path(__file__).with_name('weapon_idle_driver_2000943_v1.py')),
        profile=profile,instruction_windows=windows,
        interpretation=['Constructor binds action_reset and idle_variation by name.',
            'The event scan recognizes WPN_IDLE_COMPLETE and clears action_reset before evaluating this update.',
            'Only action_idle accumulates graph-context delta seconds in member0x2c8.',
            'WPN_IDLE_COMPLETE and a strictly-greater-than3second accumulator increment idle_variation by1, set action_reset and zero the accumulator.',
            'On a changed state50 or timestamp, idle entry resets the accumulator and seeds idle_variation with float32(entity_index+int(float32(float32(timestamp*64)+0.5))).',
            'The entity index is resolved from the entity identity table; it is not a serial or the low bits of an unchecked pointer.'],
        native_execution=False,process_memory_writes=False,game_files_modified=False)
    args.out.mkdir();path=args.out/'driver.json';path.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(report=io.pin(path),minimum_idle_seconds=profile['minimum_idle_seconds'])))


if __name__=='__main__':main()

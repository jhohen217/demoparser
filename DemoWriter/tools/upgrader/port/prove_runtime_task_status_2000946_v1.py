"""Bind the task skip flag and Execute stores; no reset/epoch claim."""
import json
from pathlib import Path

from .port_client_static import Image, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    rows = []
    for name, path, digest, spans in (
        ('client.dll', io.GAME/'csgo/bin/win64/client.dll',
         '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D',
         [('task_skip_flag', 0x12f4730, 0x12f473e), ('execute_dispatch', 0x12f47e0, 0x12f47f5),
          ('aim_execute_flag_store', 0x704458, 0x70445c)]),
        ('server.dll', io.GAME/'csgo/bin/win64/server.dll',
         '49BE21E8C22A1EBC7DA09BAA77568CF69D229EAE0C434C1AEF5E405910D6FDDD',
         [('aim_execute_flag_store', 0x8a2768, 0x8a276c)]),
    ):
        im = Image(path, digest)
        witnesses = []
        for label, start, end in spans:
            ins = im.linear(start, end)
            io.require(ins[-1].address-im.base+ins[-1].size == end, 'Whole task status witness required')
            witnesses.append(dict(name=label, rva=hex(start), bytes=im.read(start, end-start).hex(),
                                  instructions=[row(im, i) for i in ins]))
        rows.append(dict(name=name, module=io.pin(path), witnesses=witnesses))
    return dict(schema='runtime-task-status-witnesses.2000946.v1', producer=io.pin(__file__), modules=rows,
                header_bytes=24, flag_offset=0x13, reset_qualified=False, bone_epoch_qualified=False)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/runtime_task_status_2000946_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

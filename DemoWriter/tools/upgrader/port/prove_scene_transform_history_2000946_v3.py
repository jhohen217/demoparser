"""Bind the distinct scene history reset-selector and newest-snapshot setter."""
import json
from pathlib import Path

from .port_client_static import Image, cfg, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    previous, base = io.document(Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v2.json')
    original, first = io.document(Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v1.json')
    image = Image(Path(base['client']['path']), base['client']['sha256'])
    table = first['vtable']
    io.require(image.u64(table+0x70)-image.base == 0xa0be70 and
               image.u64(table+0x20)-image.base == 0xa00400,
               'Concrete selector store and newest-snapshot apply methods required')
    functions = []
    for name, entry in (('entity_reset_all_variable_modes', 0xb0ca30),
                        ('actual_selector_store', 0xa0be70),
                        ('apply_newest_history_snapshot', 0xa00400)):
        instructions, external = cfg(image, entry)
        io.require(not external, 'Complete native scene reset path required')
        functions.append(dict(name=name, entry=entry, instructions=[row(image, i) for i in instructions]))
    witnesses = []
    for name, start, end in (('reset_mode_argument', 0xb0ca39, 0xb0ca42),
                             ('reset_selector_then_apply_newest', 0xb0cb2b, 0xb0cb53),
                             ('newest_context_selection', 0xa00409, 0xa0043e),
                             ('newest_snapshot_apply_callback', 0xa00489, 0xa004ac)):
        instructions = image.linear(start, end)
        io.require(instructions[-1].address-image.base+instructions[-1].size == end,
                   'Whole native reset witness required')
        witnesses.append(dict(name=name, rva=hex(start), bytes=image.read(start, end-start).hex(),
                              instructions=[row(image, i) for i in instructions]))
    return dict(schema='scene-transform-history-profile.2000946.v3', producer=io.pin(__file__),
        previous_profile=previous, original_profile=original, client=base['client'],
        vtable=table, selector_setter=0xa0be70, newest_snapshot_method=0xa00400,
        reset_variables=0xb0ca30, selector_vslot=0x70, newest_snapshot_vslot=0x20,
        selector_in_header=0x12, selector_signed_bits=3, secondary_history_flag=0x20,
        reset_selector_is_context_index=True, reset_uses_newest_active_entry=True,
        cached_interpolation_output_is_not_rewritten_by_reset=True,
        witnesses=witnesses, functions=functions,
        meaning='The entity reset stores its mode directly as the selector and calls virtual20 with '
                'that same mode. Virtual20 selects history0 or history1, reads its newest active '
                'value and invokes the scene apply callback. This is distinct from the variable '
                'interpolation loop storing phase-minus-one. Neither tag alone is a completion fence.',
        last_reset_call_observed=False, scene_reset_replay_qualified=False, conversion_qualified=False)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v3.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))

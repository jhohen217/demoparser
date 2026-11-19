"""Create explicit basic-reader source successors from immutable prior files.

Only the listed build identities, regenerated reports and rederived globals
change. Full animation-history/task capture remains a separate port.
"""
import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io

OLD_CLIENT = '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D'
NEW_CLIENT = '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE'


def emit(name, replacements):
    root = Path(__file__).parent
    source = root/(name+'_2000946_v1.py')
    target = root/(name+'_2000947_v1.py')
    text = source.read_text(encoding='utf8')
    for old, new in replacements:
        io.require(old in text, 'Missing exact port operand: '+old)
        text = text.replace(old, new)
    if target.exists():
        io.require(target.read_bytes() == text.encode('utf8'), 'Existing versioned source differs')
    else:
        with target.open('x', encoding='utf8', newline='') as stream:
            stream.write(text)
    print(io.pin(target))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--stage', choices=('locators', 'readers'), required=True)
    args = parser.parse_args(argv)
    io.require(io.pin(io.GAME/'csgo/bin/win64/client.dll')['sha256'] == NEW_CLIENT,
               'Exact target client required')
    if args.stage == 'locators':
        emit('locate_readonly_pose', [('2000946', '2000947'), ('1.41.9.8', '1.41.9.9')])
        emit('locate_readonly_runtime', [('2000946', '2000947'), (OLD_CLIENT, NEW_CLIENT)])
        return
    pref, pose = io.document(io.SCRATCH/'readonly-pose-candidates-2000947-v1.json')
    rref, runtime = io.document(io.SCRATCH/'readonly-runtime-candidates-2000947-v1.json')
    io.require(len(pose['entity_global_candidates']) == 1 and len(pose['clock_votes']) == 1 and
               next(iter(pose['clock_votes'].values())) == 16, 'Exact unique entity globals and sixteen clock votes required')
    entity = pose['entity_global_candidates'][0]
    operands = entity['operands']
    io.require(len(operands) == 2 and all(len(row['rip_targets']) == 1 for row in operands), 'Two unique globals required')
    system, chunks = [row['rip_targets'][0] for row in operands]
    clock = next(iter(pose['clock_votes']))
    common = [('2000946', '2000947'), (OLD_CLIENT, NEW_CLIENT)]
    emit('readonly_pose', common+[
        ('D3DC78AC3E8D5553E85A43C152BF15866A581B360C4222B1176DF0850828846D', pref['sha256']),
        ('3D35D53A2BF6EA11C9822C611714A48CEA2AF8D354D343DA74A4C22807BCBBF7', rref['sha256']),
        ('0x23ad148', system), ('0x23612e0', chunks), ('0x2223ad0', clock),
        ('0x15b4bff', entity['start']),
    ])
    emit('readonly_scene_owner', [(OLD_CLIENT, NEW_CLIENT), ('0x23612e0', chunks)])
    emit('readonly_observer_modes', [('2000946', '2000947')])


if __name__ == '__main__':
    main()

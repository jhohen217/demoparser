"""Prepare the installed build's read-only body context and resource-table bindings."""

import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static
from ..weapon_model_resources_v1 import vpk_entries
from .prepare_task_readers_2000947_v1 import bind_resource_runtime, create
from .readonly_pose_2000948_v1 import CLIENT_SHA


def main():
    profiles = Path(__file__).parents[1]/'profiles'
    ref, evidence = io.document(io.SCRATCH/'task-reader-static-candidates-2000948-v1.json')
    client, resource = evidence['current_modules']
    inputs = [ref, client, resource, *evidence['old_profiles']]
    io.require(evidence['schema'] == 'task-reader-static-candidates.2000948.v1'
               and not evidence['unresolved'] and client['sha256'] == CLIENT_SHA
               and all(io.pin(value['path']) == value for value in inputs),
               'Exact complete task-reader relocation evidence required')
    c = static.Image(client['path'], client['sha256'])
    r = static.Image(resource['path'], resource['sha256'])
    rows = {row['name']: row for family in evidence['groups'].values() for row in family}
    outputs = []
    for family, source, target in (
        ('context','animtask_context_2000943_v2.json','animtask_context_2000948_v2.json'),
        ('resources','task_resource_bindings_2000943.json','task_resource_bindings_2000948.json'),
    ):
        prior_ref, profile = io.document(profiles/source)
        io.require(prior_ref in inputs, 'Original task layout evidence changed')
        profile['schema'] = profile['schema'].replace('2000943', '2000948')
        profile['relocation_evidence'] = ref
        for key in ('witnesses', 'client_witnesses'):
            if key in profile:
                profile[key] = [dict(name=old['name'], **rows[old['name']]['matches'][0]) for old in profile[key]]
        if family == 'context':
            profile['client'] = client
        else:
            profile.update(client_sha256=client['sha256'], module=resource)
            bind_resource_runtime(c, r, rows, profile)
        outputs.append(create(profiles/target, profile))
    vpk = io.pin(io.GAME/'csgo/pak01_dir.vpk')
    entries, _ = vpk_entries(Path(vpk['path']).read_bytes())
    names = sorted(name for name in entries if name.startswith('animation/')
                   and name.endswith(('.vnmgraph_c','.vnmclip_c')))
    io.require(0 < len(names) <= 4096 and all(io.pin(value['path']) == value for value in [*inputs, vpk]),
               'Installed animation inventory changed or out of range')
    inventory = create(io.SCRATCH/'current-installed-animation-names-2000948-v1.json',
                       dict(schema='installed-animation-name-index.v1', vpk=vpk, names=names))
    print(json.dumps(dict(profiles=outputs, animation_inventory=inventory, native_execution=False)))


if __name__ == '__main__':
    main()

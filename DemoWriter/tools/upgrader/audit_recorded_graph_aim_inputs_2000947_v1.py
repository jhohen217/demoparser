"""Inspect exact packet Aim inputs and serialized angles in a closed control.

No recoil formula or native animation-time equivalence is assumed. The CSV is
used only for its byte-exact task payload; scalar CSV cells are compared with
the typed resident reader to expose missing baseline values and rounding.
"""
import argparse
import csv
import json
import subprocess
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import packet_server_clock
from .audit_native_recipe_epochs_v5 import HEADER_PATHS, header_value
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire
from .task_resource_index_map_v2 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .source_aim_values_v1 import source_angles
from .source_graph_aim_inputs_2000947_v1 import FIELDS, recorded_inputs


CSV_FIELDS = {
    'aim_punch_pitch': ('predictable_angle', 0),
    'aim_punch_yaw': ('predictable_angle', 1),
    'aim_punch_vel_pitch': ('predictable_velocity', 0),
    'aim_punch_vel_yaw': ('predictable_velocity', 1),
    'aim_punch_tick': ('predictable_tick', None),
    'aim_punch_fraction': ('predictable_fraction', None),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('control', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--from-label', type=int, required=True)
    parser.add_argument('--to-label', type=int, required=True)
    args = parser.parse_args(argv)
    cr, control = io.document(args.control)
    io.require(control['schema'] == 'native-weapon-idle-control.2000947.v1'
               and control['owned_process_closed'] and control['process_exit_code'] == 0
               and control['state'] == 'observations_collected', 'Closed current-build control required')
    source = control['recorded_demo']
    io.require(pin_demo(source['path']) == source, 'Untouched recorded source required')
    io.require(2 <= args.from_label <= args.to_label < 10000000
               and args.to_label-args.from_label < 96, 'Bounded consecutive labels required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    labels = list(range(args.from_label, args.to_label+1))
    data = Path(source['path']).read_bytes()
    checkpoints = {f[2] for f in wire.frames(data) if f[1] & ~64 == 13}
    local = control['local_player']
    pawn, serial = local['pawn_index'], local['pawn_wire_handle'] >> 14
    cid = class_id(data, 'CCSPlayerPawn')
    tools, mapping = Toolset(), ResourceIndexMap.current()
    query = args.out.with_suffix('.temporary-query.json')
    with query.open('x', encoding='utf8', newline='') as stream:
        json.dump(dict(queries=[dict(tick=t, entity_id=pawn, serial=serial,
                                    class_id=cid, field_paths=[]) for t in labels]), stream)
    command = [str(tools.tool('audit-entity-fields')), source['path'], str(query)]
    raw = subprocess.check_output(command, timeout=180)
    io.require(len(raw) < 16*1024**2, 'Bounded complete resident response required')
    resident, duplicates = reconcile(json.loads(raw), checkpoints)
    selected = recorded_inputs(resident, entity_id=pawn, class_id=cid, serial=serial, labels=labels)
    clock = {label: tick for tick, label in packet_server_clock(data, labels).items()}
    io.require(set(clock) == set(labels), 'Actual server clock for every packet required')
    versions = {}
    for row in resident:
        if row['field_path'] == HEADER_PATHS['version']:
            io.require(row['tick'] not in versions, 'One exact recipe version per packet required')
            versions[row['tick']] = header_value('version', row)
    io.require(set(versions) == set(labels), 'Complete recorded recipe versions required')
    csv_path = args.out.with_suffix('.temporary.csv')
    io.require(not csv_path.exists(), 'Fresh temporary byte export required')
    export = [str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(pawn),
              '--from', str(labels[0]), '--to', str(labels[-1]), '--output', str(csv_path)]
    subprocess.run(export, check=True, capture_output=True, timeout=180)
    with csv_path.open(newline='', encoding='utf8') as stream:
        exported = list(csv.DictReader(stream))
    io.require(len(exported) == len(labels) and {int(r['tick']) for r in exported} == set(labels),
               'Exactly one byte export per selected label required')
    by_label = {int(r['tick']): r for r in exported}
    for record in selected:
        label, fields = record['label'], record['fields']
        row, version = by_label[label], versions[label]
        context = dict(mapping.context(2 if version & 0xffff == 2 else version), recipe_version=version)
        payload = bytes(int(row['b'+str(i)]) for i in range(int(row['payload_len'])))
        topology = bytes.fromhex(row['topology_hex'])
        task = decode(topology, payload, context)
        io.require(encode_fields(task['payload']) == payload and encode_fields(task['topology']) == topology,
                   'Full vector and topology round trip required')
        aims = [t for t in task['tasks'] if t['type_id'] == 14]
        io.require(len(aims) == 1, 'Exactly one recorded Aim task required')
        prefix = f"task{aims[0]['index']}.aim."
        aim = {f['name'][len(prefix):]: f['raw'] for f in task['payload']['fields']
               if f['name'].startswith(prefix)}
        eye_only = source_angles(fields['eye']['value'], fields['body']['value'])
        angles = dict(yaw=aim['member74.raw16']/65535*180-90,
                      pitch=aim['member78.raw16']/65535*180-90)
        csv_cells = {}
        for column, (key, component) in CSV_FIELDS.items():
            value = fields[key]['value'] if component is None else fields[key]['value'][component]
            csv_cells[column] = dict(column_present=column in row, raw_cell=row.get(column),
                resident_value=value, resident_field_present=True,
                csv_cell_blank=column in row and row[column] == '')
        record.update(server_tick=clock[label], recipe_version=version,
            slot=int(row['slot']), topology_hex=row['topology_hex'], payload_bytes=len(payload),
            aim_fields=aim, serialized_angles=angles, eye_only_angles=eye_only,
            serialized_minus_packet_eye_only={axis: angles[axis]-eye_only[axis] for axis in ('pitch', 'yaw')},
            csv_scalar_cells=csv_cells)
    tools.check_unchanged()
    io.require(pin_demo(source['path']) == source and io.pin(args.control) == cr, 'Diagnostic inputs changed')
    result = dict(schema='recorded-graph-aim-input-audit.2000947.v1', producer=io.pin(__file__),
        input_reader=io.pin(Path(recorded_inputs.__code__.co_filename)), control=cr, source=source,
        identity=dict(entity_id=pawn, serial=serial, class_id=cid),
        resource_map=mapping.reference, toolset=tools.receipt(), commands=[command, export],
        identical_checkpoint_rows=duplicates, rows=selected, selected_labels=len(labels),
        temporary_exports_pending_retirement=[io.pin(query), io.pin(csv_path)],
        all_required_typed_resident_fields_present=True, full_vector_roundtrips_pass=True,
        base_angle_is_not_evaluated_punch=True, native_animation_time_equivalence_qualified=False,
        source_recoil_integration_qualified=False, recipe_bytes_changed=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    rr, saved = io.document(args.out)
    io.require(saved == result, 'Saved diagnostic must reproduce all input rows')
    print(json.dumps(dict(report=rr, labels=len(labels),
        blank_csv_cells=sum(cell['csv_cell_blank'] for r in selected for cell in r['csv_scalar_cells'].values()),
        maximum_packet_pitch_difference=max(abs(r['serialized_minus_packet_eye_only']['pitch']) for r in selected))))


if __name__ == '__main__':
    main()

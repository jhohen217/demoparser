"""Compare generated Aim under an explicit, unqualified packet-clock hypothesis.

The server getter's +1 is static evidence; equating its world tick with the
packet's server tick is still unqualified. Neither this diagnostic nor a small
encoding error authorizes transferring current recoil semantics to old demos.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .recoil_evaluator_values_2000947_v1 import service
from .source_aim_values_v1 import source_angles, f32


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--recorded-inputs', type=Path, nargs=2, required=True)
    p.add_argument('--static-port', type=Path, required=True)
    p.add_argument('--clock-policy', choices=['packet_server_tick_plus_one_unqualified'], required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    sr, static = io.document(args.static_port)
    io.require(static['server_getter_advances_world_tick_by_one']
               and static['model'] == io.pin(Path(service.__code__.co_filename)), 'Exact current server getter/model evidence required')
    inputs, predictions = [], []
    for path in args.recorded_inputs:
        rr, recorded = io.document(path)
        io.require(recorded['all_required_typed_resident_fields_present'] and recorded['full_vector_roundtrips_pass'],
                   'Complete typed source inputs and round-tripped recipes required')
        io.require(io.pin(recorded['source']['path']) == recorded['source']
                   and io.pin(recorded['input_reader']['path']) == recorded['input_reader'], 'Exact original source/typed reader required')
        inputs.append(rr)
        # Generate all values before reading the serialized Aim fields below.
        generated = []
        for row in recorded['rows']:
            fields = {key: value['value'] for key, value in row['fields'].items()}
            when = dict(tick=row['server_tick']+1, fraction=0.)
            punch = service(dict(angle=fields['predictable_angle'], velocity=fields['predictable_velocity'],
                time=dict(tick=fields['predictable_tick'], fraction=fields['predictable_fraction'])),
                dict(angle=fields['unpredictable_angle'], time=dict(tick=fields['unpredictable_tick'], fraction=0.)),
                when, doubled=True)
            eye = [f32(f32(fields['eye'][i])+punch['angle'][i]) for i in (0, 1)]+[0.]
            generated.append(dict(label=row['label'], assumed_evaluation_time=when, punch=punch,
                                  angles=source_angles(eye, fields['body']),
                                  raw_eye_only_angles=source_angles(fields['eye'], fields['body'])))
        predictions.append((rr, recorded, generated))
    rows = []
    for rr, recorded, generated in predictions:
        observed = {row['label']: row for row in recorded['rows']}
        for predicted in generated:
            actual = observed[predicted['label']]
            fields = actual['aim_fields']
            errors, baseline = {}, {}
            for axis, member in [('yaw', 'member74'), ('pitch', 'member78')]:
                errors[axis] = predicted['angles'][member+'_raw16']-fields[member+'.raw16']
                baseline[axis] = predicted['raw_eye_only_angles'][member+'_raw16']-fields[member+'.raw16']
            rows.append(dict(source_audit=rr, **predicted, recorded_aim_raw16={
                'yaw':fields['member74.raw16'], 'pitch':fields['member78.raw16']},
                generated_minus_recorded_raw16=errors, eye_only_minus_recorded_raw16=baseline))
    summary = {axis: dict(rows=len(rows), generated_exact=sum(row['generated_minus_recorded_raw16'][axis] == 0 for row in rows),
        generated_maximum_absolute_counts=max(abs(row['generated_minus_recorded_raw16'][axis]) for row in rows),
        eye_only_exact=sum(row['eye_only_minus_recorded_raw16'][axis] == 0 for row in rows),
        eye_only_maximum_absolute_counts=max(abs(row['eye_only_minus_recorded_raw16'][axis]) for row in rows))
        for axis in ('pitch', 'yaw')}
    result = dict(schema='recorded-recoil-aim-clock-hypothesis-diagnostic.2000947.v1',producer=io.pin(__file__),
        inputs=inputs, static_port=sr, model=static['model'], clock_policy=args.clock_policy,
        summary=summary, rows=rows, predictions_completed_before_serialized_aim_comparison=True,
        current_world_tick_equals_packet_tick_qualified=False, source_pause_inputs_observed=False,
        source_damage_react_bypass_qualified=False, old_build_recoil_transfer_qualified=False,
        source_pose_accuracy_qualified=False, demo_or_recipe_bytes_modified=False, conversion_qualified=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase source diagnostic required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary, source_clock_binding_qualified=False)))


if __name__ == '__main__':
    main()

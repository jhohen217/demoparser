"""Check source-derived body/eye samples together without changing seam gates."""
import argparse
import collections
import json
import math
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .replay_body_pose_history_v1 import replay
from .qangle_replay_policy_v3 import prediction as eye_prediction
from .verify_procedural_eye_geometry_v1 import verify_row
from .port.port_client_static import Image
from .source_sampled_aim_v1 import angular_error, body_angles, source_relative, step


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('plan','observation','body-audit','eye-audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    pr,plan=io.document(args.plan)
    nr,native=document(args.observation)
    br,body=document(args.body_audit)
    er,eye=document(args.eye_audit)
    io.require(native['demo']==plan['source']==body['source']==eye['source']==pin_demo(native['demo']['path']) and
               native['recording_provenance']['kind']=='genuine' and body['observation']==eye['observation']==nr and
               body['plan']==pr and body['all_observed_pose_replay_bit_exact'] and eye['replay_check_pass'] and
               not native['failures'] and native['owned_process_closed'] and native['process_exit_code']==0,
               'Same complete genuine-source body/eye observations required')
    io.require(all(native[k]for k in('source_unchanged','runtime_unchanged','adapter_sources_unchanged',
        'alias_removed','fps_limit_controls_restored','demo_prediction_control_restored')) and
        all(io.pin(r['path'])==r for r in native['adapter_sources']), 'Fully restored immutable capture required')
    _,angle_design=io.document(Path(eye['design']['path']))
    qr,profile=io.document(Path(eye['native_blend_profile']['path']))
    gr,geometry_profile=io.document(Path(__file__).parent/'profiles/procedural_eye_2000946_v1.json')
    image=Image(Path(geometry_profile['client']['path']),geometry_profile['client']['sha256'])
    sentinel=struct.unpack('<f',image.read(geometry_profile['globals']['sampler_sentinel'],4))[0]
    allowance=angle_design['maximum_angle_error_degrees']
    io.require(allowance==8*2**-16 and qr==plan['eye_profile'] and
               io.pin(Path(replay.__code__.co_filename))==plan['body_replay'] and
               io.pin(Path(eye_prediction.__code__.co_filename))==plan['eye_replay'], 'Established immutable body/eye primitives required')
    raw=[r for w in native['running_windows']for r in w['rows']]
    io.require(len(raw)==len(body['rows'])==len(body['replay_checks'])==len(eye['rows']), 'Every unfiltered sample required')
    rr,recipes=document(Path(body['recipe_epochs']['path']))
    io.require(rr==body['recipe_epochs']==eye['recipe_epochs'] and len(recipes['rows'])==len(raw),
               'Exact same-observation recipe provenance required')
    checked=[]
    for r,b,e,recipe in zip(raw,body['replay_checks'],eye['rows'],recipes['rows']):
        h=r['graph_fields']['_observed_body_pose_history'];g=h['procedural_eye']
        io.require(h['body_and_eye_observed_in_same_recipe_pose_bracket'] and
                   r['demo_label']==b['label']==e['demo_label']==recipe['demo_label'], 'Exact same-frame body/eye identity required')
        body_replay=replay(h)
        io.require(body_replay.pop('predicted_hex')==h['cached_output']['transforms_hex']==h['scene_input']['transforms_hex'] and
                   all(b[k]==v for k,v in body_replay.items()), 'Native body replay must recompute exactly')
        predicted=eye_prediction(g,profile['blend_constants'])
        io.require(predicted==e['prediction'] and predicted['maximum_angle_error']<=allowance and
                   all(m['f32_bit_exact']for m in e['source_matches']), 'Source-bound eye sampler must recompute')
        packet,=recipe['matched_packet_labels'];source_eye=eye['source_angle_values'][str(packet)]
        exact=struct.pack('<3f',*source_eye)==struct.pack('<3f',*g['direct_network_angles'])
        geometry=verify_row(dict(procedural_input=g,source_comparison=dict(native_direct_angles=g['direct_network_angles'],
            source_angles=source_eye,f32_bit_exact=exact)),geometry_profile,sentinel)
        io.require(exact and geometry['cache_time_matches'] and g['profile']==gr,
                   'Every native direct eye input and cached timestamp must match source')
        sampled_body=body_angles(body_replay,eye['source_packet_clock'],eye['source_body_angle_values'],profile['blend_constants'])
        error=angular_error(sampled_body,g['body_abs_angles'])
        io.require(g['scene_parent_raw']==0 and g['loaded_scene_angle_fields']==dict(m_pParent=0x38,m_angAbsRotation=0xd4,
                   m_angRotation=0xb8,m_nodeToWorld=0x10) and error<=allowance,
                   'Original unparented body-angle sample must agree with loaded named scene angles')
        clock=r['graph_fields']['_observation_clock']['before']
        io.require(clock==h['observed_actor_clock'] and clock['time_candidate']==g['requested_time']==
                   h['call_argument_observation']['requested_time'], 'Actual body/eye sampler times must equal the paired observation clock')
        checked.append(dict(label=r['demo_label'],client_tick=r['client_tick'],client_frame=r['client_frame'],
            observed_time=clock['time_candidate'],body_sampled_source_angles=sampled_body,
            eye_sampled_source_angles=predicted['predicted_angles'],
            source_sampled_relative_aim=source_relative(predicted['predicted_angles'],sampled_body),
            native_scene_body_angles=g['body_abs_angles'],source_body_angle_error_degrees=error,
            geometry=geometry,body_sampler=body_replay,eye_sampler=predicted,
            source_clock_added_offset=0,rendered_root_basis_used_for_source_aim=False))
    first={}
    for r in checked:first.setdefault(r['label'],r)
    boundaries=[]
    for row in raw:
        boundary=row.get('label_boundary')
        if boundary and boundary['demo_label']==boundary['previous_demo_label']+1:
            before,after=first[boundary['previous_demo_label']],first[boundary['demo_label']]
            boundaries.append(dict(**step(before,after),raw_metrics=boundary))
    missing=[dict(start=w['requested_tick'],labels=sorted(set(range(w['requested_tick'],w['requested_tick']+32))-
        {r['demo_label']for r in w['rows']}))for w in native['running_windows']]
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase combined phase audit required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    summary=dict(rows=len(raw),body_replay_exact=len(raw),eye_source_rows_exact=len(raw),
        maximum_source_body_angle_error=max(r['source_body_angle_error_degrees']for r in checked),
        maximum_eye_angle_error=max(r['eye_sampler']['maximum_angle_error']for r in checked),
        source_relative_aim_boundary_pairs=len(boundaries),missing_labels=sum(len(w['labels'])for w in missing))
    result=dict(schema='combined-source-body-eye-phase-audit.2000946.v1',producer=io.pin(__file__),
        plan=pr,observation=nr,body_audit=br,eye_audit=er,recipe_epochs=rr,source=native['demo'],rows=checked,
        sampled_aim_producer=io.pin(Path(__file__).with_name('source_sampled_aim_v1.py')),
        boundaries=boundaries,summary=summary,missing_labels=missing,
        source_sampled_relative_aim_checked=True,original_failed_seam_gates_unchanged=True,
        full_source_pose_accuracy_qualified=False,new_seam_gate_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),summary=summary)))


if __name__=='__main__':main()

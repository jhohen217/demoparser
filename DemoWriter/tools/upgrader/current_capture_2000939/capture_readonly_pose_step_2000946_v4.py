"""Owned current-client source-selected poses, numeric only and no injection.

Seek targets are requests. Store the actual paused console label separately;
no claim of tick/renderer phase or full conversion qualification is implied.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import uuid

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..demo_file_io_v1 import pin_demo
from ..read_netcon_tcp_rows_winapi_v1 import read_netcon_tcp_rows
from .readonly_pose_2000943_v1 import OwnedReader
from ..readonly_pose_metrics_v1 import JOINTS, compact_pose, gait_joint_positions, joint_positions, LabelPoseTracker
from .readonly_observer_modes_2000943_v1 import IN_EYE,CHASE,validate_observer_modes,require_follow_target


DEMO_SHA = 'AB75B06AF5FDBDDF9DA6903AF86221DF633B95E31DDA1A66933F2C7BB402E441'
BOUNDARIES_SHA = '67ACEDECE8BBE5962BD8361F4D7833B776B2F708E3442D9857EA6ACD5C67C98A'
PORT = 31397


def retryable_pose_error(error):
    """Re-read a complete snapshot on temporal equality failure only.

    Layout, identity, range, module and nonfinite-data refusals stay fatal.
    The caller retains the fixed twenty-attempt bound and all original guards.
    """
    message=str(error)
    return (message.endswith('changed across paired reads')or
        message in ('Fast pose/frame changed across paired reads','Transient pose/lifetime changed across paired reads')or
        message.startswith('Task ')and any(s in message for s in (' belongs to another ',' belong to another '))
        and message.endswith('tick/time'))


def main(argv=None, *, reader_class=OwnedReader, observer_validator=validate_observer_modes,
         capture_family='2000943', adapter_source=None, adapter_dependencies=(),
         task_readers=None, task_inventory=None, lifecycle_module=None,recording_validator=None,preroll_runner=None,console_control=None,
         exact_seek_waiter=None, paused_render_probe=None, run_seconds_by_tick=None, prepare_running_actor=None,
         continuous_opening_probe=None, continuous_actor_trace=None):
    import importlib
    task_defaults={
        'context':('readonly_animtask_context_2000943_v1','task_context'),
        'wire':('readonly_task_wire_state_2000943_v1','task_wire_state'),
        'resources':('readonly_task_resources_2000943_v1','task_resources'),
        'masks':('readonly_task_masks_2000943_v1','task_masks'),
        'cache':('readonly_task_pose_cache_2000943_v1','task_pose_cache'),
        'identity':('readonly_weapon_identity_2000943_v1','weapon_identity'),
        'hud':('readonly_hud_pose_2000943_v1','hud_pose_links')}
    def selected_task_reader(name):
        if task_readers is not None:
            io.require(name in task_readers,'Unported selected native reader: '+name)
            return task_readers[name]
        module,method=task_defaults[name]
        return getattr(importlib.import_module('.'+module,__package__),method)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ticks', type=int, nargs='+', default=[1500, 2000])
    parser.add_argument('--demo', type=Path, help='Alternative r22-derived candidate with the same source roster')
    parser.add_argument('--sha256', help='Required exact SHA-256 with --demo')
    parser.add_argument('--follow-player', help='Follow this exact player name before observing')
    parser.add_argument('--only-pawn', type=int, help='Restrict observations to one member of the source roster')
    parser.add_argument('--body-lifecycle',action='store_true',help='Separate graph/cache metadata mode, including dead source pawns; no pose or weapon claims')
    parser.add_argument('--task-factory',action='store_true',help='Add paired factory descriptors and exact loaded-module creator witnesses to paused lifecycle metadata')
    parser.add_argument('--settle', type=float, default=0, help='Additional paused rendering seconds after the seek')
    parser.add_argument('--fixed-frame-time',type=float,
                        help='Optional host_framerate frame-time control in seconds (.001 to.05), read back and restored before close')
    parser.add_argument('--fixed-frame-time-during-run', action='store_true',
                        help='Apply the requested frame time only after exact paused preroll for each pose window')
    parser.add_argument('--fps-limit',type=int,help='Optional owned fps_max cap (30..300), read back and restored')
    parser.add_argument('--fps-restore-from',type=Path,help='Recover the recorded original FPS value from a closed owned run')
    parser.add_argument('--skip-owner-inventory', action='store_true')
    parser.add_argument('--paired-owner-inventory',action='store_true',help='Require two equal model/attachment inventories while paused')
    parser.add_argument('--fast', action='store_true', help='Use guarded paired array reads after model metadata validation')
    parser.add_argument('--control-recording', type=Path, help='Closed genuine current-build control receipt to replay')
    parser.add_argument('--map-model-receipt', type=Path, help='Geometry-checked map correction receipt to observe')
    parser.add_argument('--map-before', action='store_true', help='Observe that receipt original for a missing-model control')
    parser.add_argument('--run-seconds', type=float, default=0, help='Bounded running numeric window after each paused sample')
    parser.add_argument('--run-timescale', type=float, default=.25)
    parser.add_argument('--run-sample-limit',type=int,default=1000,help='Bounded numeric observations per running window (1..6000)')
    parser.add_argument('--label-boundaries',action='store_true',help='Measure first accepted poses across running demo labels')
    parser.add_argument('--gait-joints', action='store_true', help='Retain pelvis, lower-leg and ankle positions on the first accepted pose of each running label')
    parser.add_argument('--named-joints', action='store_true', help='Retain named body joints on the first accepted pose of each running label')
    parser.add_argument('--seek-timescale',type=float,default=1,help='Playback rate after seek until the paused observation')
    parser.add_argument('--observer-modes',type=int,nargs='+',choices=[IN_EYE,CHASE],default=[CHASE],help='Requested modes: 2=in-eye, 3=chase')
    parser.add_argument('--weapon-state',action='store_true',help='Include paired schema-guarded active-weapon state reads')
    parser.add_argument('--weapon-identity',action='store_true',help='Include paired schema-guarded item definition and subclass reads')
    parser.add_argument('--hud-pose-links',action='store_true',help='Read paired actual HUD arm/weapon cached bones alongside server models')
    parser.add_argument('--task-context',action='store_true',help='Read paired exact-build serialization context and actual resource-index width')
    parser.add_argument('--task-wire-state',action='store_true',help='Read the paired schema-bound dynamic task vector header without its data')
    parser.add_argument('--task-wire-data',action='store_true',help='Also observe up to512 candidate dynamic task bytes through the bounded header')
    parser.add_argument('--task-resources',action='store_true',help='Read paired task resource names/IDs through the bound current resource system')
    parser.add_argument('--task-resource-indices',type=int,nargs='+',help='Optional explicit subset instead of the full task resource table')
    parser.add_argument('--task-mask-bindings',action='store_true',help='Observe bound skeleton/graph identities and mask-name definition lookups')
    parser.add_argument('--task-pose-cache',action='store_true',help='Observe persistent native pose-cache groups using read-only ID lookup')
    parser.add_argument('--exact-seek',action='store_true',help='Rewind to the opening checkpoint and require the exact paused label')
    parser.add_argument('--opening-tick',type=int,choices=(0,1),default=1,
                        help='First checkpoint used for exact seek playback')
    parser.add_argument('--observer-preroll-ticks',type=int,default=0,
                        help='Preselect pawn/camera this many ticks before the final exact seek (up to128); no rendered-phase claim')
    parser.add_argument('--observer-probes',type=Path,help='Pinned named observer entities to inspect independently of living pawn poses')
    parser.add_argument('--weapon-probe-plan',type=Path,help='Source-verified held windows; sample one point per class/subclass in this session')
    parser.add_argument('--source-weapon-plan',type=Path,help='Source-wide plan supplying its demo, exact roster and larger tick extent')
    parser.add_argument('--probe-classes',nargs='+',help='Explicit diagnostic subset of weapon classes from --weapon-probe-plan')
    parser.add_argument('--probe-ticks', type=int, nargs='+', help='Exact subset of unique labels in a source-wide plan')
    args = parser.parse_args(argv)
    if continuous_opening_probe is not None:
        io.require((args.only_pawn is not None or continuous_actor_trace is not None)
                   and not any((args.exact_seek, args.follow_player,
                   args.run_seconds, args.source_weapon_plan, args.map_model_receipt,
                   args.observer_probes, args.weapon_probe_plan)),
                   'Continuous opening probe requires a selected pawn or an explicit source roster')
    if continuous_actor_trace is not None:
        io.require(continuous_opening_probe is not None and args.demo is not None and args.sha256 is not None,
                   'An explicit demo and continuous probe are required for a separate source roster')
    io.require(not args.task_factory or args.body_lifecycle and not args.run_seconds,
               'Task factory inspection requires paused lifecycle metadata only')
    io.require(not (args.gait_joints or args.named_joints) or
               (args.run_seconds > 0 and args.label_boundaries and not args.body_lifecycle),
               'Gait trace requires running pose label boundaries')
    if args.body_lifecycle:
        io.require(args.only_pawn is not None and args.skip_owner_inventory and args.exact_seek and
            not any((args.follow_player,args.control_recording,args.map_model_receipt,args.observer_probes,
                args.weapon_probe_plan,args.source_weapon_plan,args.hud_pose_links,args.weapon_state,args.weapon_identity,
                args.task_context,args.task_wire_state,args.task_wire_data,args.task_pose_cache,args.task_resources,
                args.task_mask_bindings,args.observer_preroll_ticks,args.paired_owner_inventory,args.label_boundaries)),
            'Lifecycle metadata requires one selected source pawn, exact seeks, no pose/weapon/observer selection and skipped inventory')
    io.require(not args.task_resources or args.task_context,'Task resources require the bound task context')
    io.require(not args.task_resource_indices or args.task_resources,'Resource indices require task resources')
    io.require(not args.task_mask_bindings or args.task_context,'Task masks require the bound task context')
    io.require(not args.task_pose_cache or args.task_context,'Task pose-cache requires the bound task context')
    io.require(not args.task_wire_data or args.task_wire_state,'Task byte observations require the bound wire-state header')
    if args.source_weapon_plan:
        io.require(not any((args.weapon_probe_plan,args.control_recording,args.map_model_receipt,
                            args.demo,args.sha256,args.only_pawn,args.follow_player,
                            args.observer_probes)),
                   'Source-wide plan supplies the complete demo, roster and observation schedule')
        args.weapon_probe_plan=args.source_weapon_plan
    io.require(not args.probe_classes or args.weapon_probe_plan,'Probe classes require a source weapon plan')
    io.require(not args.probe_ticks or (args.source_weapon_plan and not args.probe_classes),
               'Tick selection requires a source-wide plan and excludes class selection')
    io.require(not (args.source_weapon_plan and args.run_seconds) or
               (args.probe_ticks and args.observer_modes == [CHASE] and args.label_boundaries and args.fast),
               'Running source probes require exact planned starts and a single chase camera')
    if args.fixed_frame_time is not None:
        import math
        io.require(math.isfinite(args.fixed_frame_time)and .001<=args.fixed_frame_time<=.05,'Bounded fixed frame time required')
    io.require(not args.fixed_frame_time_during_run or
               (args.fixed_frame_time is not None and args.run_seconds > 0 and not args.body_lifecycle and args.exact_seek),
               'Running-only frame timing requires a fixed value and an exact-seek pose window')
    io.require(args.fps_limit is None or 30<=args.fps_limit<=300,'Bounded owned FPS limit required')
    io.require(not args.fps_restore_from or args.fps_limit is not None,'FPS recovery needs an owned cap test')
    io.require(0<=args.observer_preroll_ticks<=128 and (not args.observer_preroll_ticks or
               args.exact_seek and (args.follow_player or args.weapon_probe_plan)),
               'Observer preroll requires bounded exact seeks and an explicit followed target')
    io.require(not (args.skip_owner_inventory and args.paired_owner_inventory),'Paired inventory cannot be skipped')
    io.require(not args.hud_pose_links or (args.paired_owner_inventory and (args.follow_player or args.weapon_probe_plan)),
               'HUD poses require a followed player and paired owner inventory')
    hud_reader = selected_task_reader('hud') if args.hud_pose_links else None
    state_reader = task_readers.get('state') if task_readers else None
    if args.weapon_state and state_reader is None:
        from .readonly_weapon_state_2000943_v1 import weapon_state as state_reader
    fresh_directory(args.out)
    io.require(1 <= len(args.ticks) <= 64 and all(2 <= t <= (8192 if args.control_recording else 6500) for t in args.ticks), 'Bounded r22/control labels required')
    io.require(0 <= args.settle <= 5, 'Bounded paused rendering interval required')
    io.require(0 <= args.run_seconds <= 30 and .1 <= args.run_timescale <= 1,
               'Bounded running window and playback rate required')
    io.require(1<=args.run_sample_limit<=6000,'Bounded running sample count required')
    io.require(.001<=args.seek_timescale<=1 and len(args.observer_modes)==len(set(args.observer_modes)),
               'Bounded seek rate and unique observer modes required')
    io.require(args.observer_modes==[CHASE] or args.follow_player or args.weapon_probe_plan,'Explicit follow player required for camera comparisons')
    io.require(args.follow_player is None or re.fullmatch(r'[A-Za-z0-9_. -]{1,64}',args.follow_player),
               'Simple exact player name required')
    map_models=None;recording_provenance=None
    io.require(not args.map_before or args.map_model_receipt,'Map-before requires a map receipt')
    if args.map_model_receipt:
        io.require(args.control_recording is None and args.demo is None and args.sha256 is None and
                   args.only_pawn is None and not args.run_seconds,'Map receipt supplies a static-model observation')
        boundary_ref,map_models=io.document(args.map_model_receipt)
        io.require(map_models['schema']=='nuke-brush-model-repair.v1' and
                   map_models['status']=='GEOMETRY_AND_RESOURCES_CHECKED','Checked map correction required')
        identity=map_models['source'] if args.map_before else map_models['output']
        demo=Path(identity['path']);expected_sha=identity['sha256'];actors={}
    elif args.source_weapon_plan:
        from .weapon_probe_schedule_2000943_v1 import source_plan_roster
        boundary_ref,source_plan=io.document(args.source_weapon_plan)
        actors,source_maximum_tick=source_plan_roster(source_plan)
        demo=Path(source_plan['candidate']['path']);expected_sha=source_plan['candidate']['sha256']
    elif args.control_recording:
        io.require(args.demo is None and args.sha256 is None,'Control receipt supplies the recorded demo identity')
        boundary_ref, control = io.document(args.control_recording)
        if recording_validator is None:
            io.require(control['schema']=='native-weapon-idle-control.'+capture_family+'.v1' and control['state']=='observations_collected' and
                       control['owned_process_closed'] and control['runtime_unchanged'] and control['recorded_demo'],
                       'Closed successful genuine control recording required')
            demo=Path(control['recorded_demo']['path']);expected_sha=control['recorded_demo']['sha256']
            actors={control['local_player']['pawn_index']:control['local_player']['pawn_wire_handle']}
        else:
            recording_provenance=recording_validator(control,boundary_ref)
            io.require(recording_provenance['kind'] in (
                       'genuine', 'derived_model_only', 'derived_recipe_only', 'derived_command_encoding'),
                       'Explicit recording provenance required')
            demo=Path(recording_provenance['demo']['path']);expected_sha=recording_provenance['demo']['sha256']
            actors=recording_provenance['actors']
    elif continuous_actor_trace is not None:
        boundary_ref, trace = io.document(continuous_actor_trace)
        io.require(trace['schema'] == 'legacy-built-timing-trace.v1' and len(trace['actors']) == 10,
                   'Complete independent source timing roster required')
        actors = {row['actor']['pawn']: row['actor']['pawn_wire'] for row in trace['actors']}
        io.require(len(actors) == 10 and all((handle&16383) == index for index,handle in actors.items()),
                   'Exact unique source pawn generations required')
        demo, expected_sha = args.demo, args.sha256.upper()
    else:
        io.require((args.demo is None) == (args.sha256 is None), '--demo and --sha256 must be supplied together')
        expected_sha = DEMO_SHA if args.sha256 is None else args.sha256.upper()
        demo = io.SCRATCH/'external-r22-public-20261116-v1/candidate.dem' if args.demo is None else args.demo
        boundary_ref, boundaries = io.document(io.ROOT/'DemoWriter/reports/build-transition-2000938-20261029/DICER-r22-full-source-boundaries-v1.json')
        io.require(boundary_ref['sha256'] == BOUNDARIES_SHA, 'Exact source roster required')
        actors = {}
        for episode in boundaries['episodes']:
            for index, handle, _, _ in episode['actors']:
                io.require(index not in actors or actors[index] == handle, 'Ambiguous source pawn generation')
                actors[index] = handle
        io.require(len(actors) == 10, 'Complete source roster required')
    io.require(len(expected_sha) == 64 and all(c in '0123456789ABCDEF' for c in expected_sha), 'Exact candidate SHA required')
    demo_ref = pin_demo(demo)
    io.require(demo_ref['sha256'] == expected_sha, 'Exact candidate/control identity required')
    observer_probes=None;probe_ref=None
    if args.observer_probes:
        probe_ref,observer_probes=io.document(args.observer_probes)
        io.require(observer_probes['schema']=='named-observer-model-probes.2000943.v1' and
                   observer_probes['demo']==demo_ref and observer_probes['expected_type']=='.?AVC_CSObserverPawn@@' and
                   observer_probes.get('expected_scene_type') in
                   ('.?AVCSkeletonInstance@@','.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@') and
                   1<=len(observer_probes['entities'])<=16,'Named observer probe plan differs')
    if args.only_pawn is not None:
        io.require(args.only_pawn in actors, 'Selected pawn is absent from source roster')
        actors = {args.only_pawn:actors[args.only_pawn]}
    io.require(not (args.weapon_state and args.follow_player) or len(actors)==1,
               'Followed weapon-state observation requires exactly one selected pawn')
    points=None;weapon_plan_ref=None
    if args.weapon_probe_plan:
        io.require(not any((args.control_recording,args.map_model_receipt,args.observer_probes,args.only_pawn,args.follow_player)) and
                   (not args.run_seconds or args.source_weapon_plan) and
                   args.exact_seek and args.weapon_identity and args.paired_owner_inventory,
                   'Weapon probe schedule requires exact seeks, weapon identity and paired inventory, without another selection mode')
        from .weapon_probe_schedule_2000943_v1 import select_points
        weapon_plan_ref,plan=io.document(args.weapon_probe_plan)
        points=select_points(plan,demo_ref,actors,maximum_tick=source_maximum_tick if args.source_weapon_plan else 6500)
        if args.probe_classes:
            from .weapon_probe_schedule_2000943_v1 import filter_classes
            points=filter_classes(points,args.probe_classes)
        if args.probe_ticks:
            from .weapon_probe_schedule_2000943_v1 import filter_ticks
            points=filter_ticks(points,args.probe_ticks)
    if args.run_seconds:
        io.require(points or len(actors) == 1 and (args.follow_player or args.body_lifecycle),
                   'Running windows require a planned probe or one explicitly selected pawn')
    if run_seconds_by_tick is not None:
        io.require(points and args.run_seconds and not args.body_lifecycle and
                   set(run_seconds_by_tick) == {p['tick'] for p in points} and
                   all(0 < v <= args.run_seconds for v in run_seconds_by_tick.values()),
                   'Each planned native window needs a bounded duration')
    io.require(not args.hud_pose_links or len(actors)==1 or points,'HUD pose links require one selected pawn')
    exe = io.GAME/'bin/win64/cs2.exe'; exe_ref = io.pin(exe)
    fps_recovery_ref=None;fps_restore_original=None
    if args.fps_restore_from:
        fps_recovery_ref,prior=io.document(args.fps_restore_from)
        controls=prior.get('owned_fps_limit_controls',[])
        io.require(prior.get('owned_process_closed')is True and prior.get('runtime')==exe_ref and
                   len(controls)==1 and controls[0]['name']=='fps_max',
                   'Recorded original must come from a closed matching owned native client')
        fps_restore_original=controls[0]['original']
    check = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                            'if(Get-Process cs2 -ErrorAction SilentlyContinue){exit 1}'], capture_output=True)
    io.require(check.returncode == 0, 'Another CS2 session exists')
    io.require(not any(r['State'] == 'Listen' for r in read_netcon_tcp_rows(PORT)), 'NetCon port already owned')
    args.out.mkdir()
    token = 'r22pose_'+uuid.uuid4().hex
    alias = io.GAME/'csgo'/(token+'.dem')
    process = None; connection = None; observer = None
    started = time.monotonic()
    import inspect
    report = dict(schema='owned-readonly-r22-poses.'+capture_family+'.v1', demo=demo_ref, runtime=exe_ref,
                  producer=io.pin(__file__), reader=io.pin(inspect.getfile(reader_class)),
                  source_roster=boundary_ref, state='starting', frames_saved=0, process_memory_writes=0,
                  engine_function_calls=0, dll_injection=False, samples=[], failures=[],
                  native_pose_qualified=False, conversion_qualified=False, promoted=False)
    report['adapter_sources']=[io.pin(inspect.getfile(observer_validator))]
    if adapter_source is not None:report['adapter_sources'].append(io.pin(adapter_source))
    report['adapter_sources'].extend(io.pin(p) for p in adapter_dependencies)
    if args.control_recording:
        kind='derived'if recording_provenance and recording_provenance['kind']!='genuine'else'genuine'
        report['schema']='owned-readonly-'+kind+'-control-playback.'+capture_family+'.v1'
        if recording_provenance is not None:report['recording_provenance']=recording_provenance
    if args.source_weapon_plan:
        report['schema']='owned-readonly-source-weapon-probes.2000943.v1'
        report['source_packet_extent']=source_maximum_tick
    if map_models:
        report.update(schema='owned-readonly-map-models.2000943.v1',map_before=args.map_before)
    if args.body_lifecycle:
        if lifecycle_module is None:
            from . import readonly_body_lifecycle_2000943_v1 as lifecycle_module
        report.update(schema='owned-readonly-body-lifecycle.'+capture_family+'.v1',body_lifecycle_source=io.pin(lifecycle_module.__file__))
        report['body_lifecycle_dependencies']=([io.pin(Path(__file__).with_name('readonly_task_factory_2000943_v1.py')),
            io.pin(Path(__file__).parents[1]/'profiles/task_factory_2000943.json')]if args.task_factory else [])
    report.update(follow_player=args.follow_player,selected_pawns=list(actors),paused_settle_seconds=args.settle,
                  opening_tick=args.opening_tick,
                  fast_mode=args.fast,seek_timescale=args.seek_timescale,requested_observer_modes=args.observer_modes,
                  exact_seek=args.exact_seek,label_boundaries=args.label_boundaries,paired_owner_inventory=args.paired_owner_inventory,
                  hud_pose_links=args.hud_pose_links)
    if args.gait_joints:
        report['gait_joints'] = True
    report['observer_preroll_ticks']=args.observer_preroll_ticks
    if args.observer_preroll_ticks:
        report['observer_preroll_source']=io.pin(Path(__file__).with_name('observer_preroll_2000943_v1.py'))
    report['fixed_frame_time']=args.fixed_frame_time
    if args.fixed_frame_time_during_run:
        report['fixed_frame_time_scope'] = 'running_pose_windows'
    report['run_sample_limit']=args.run_sample_limit
    report['fps_limit']=args.fps_limit
    if fps_recovery_ref:report['fps_limit_recovery_source']=fps_recovery_ref
    task_resource_names=None
    if args.task_resources:
        io.require(len(actors)==1,'Task-resource metadata requires one explicit actor')
        resource_names_ref,resource_inventory=io.document(task_inventory or io.SCRATCH/'current-installed-animation-names-2000943-v1.json')
        io.require(resource_inventory['schema']=='installed-animation-name-index.v1'and
                   io.pin(resource_inventory['vpk']['path'])==resource_inventory['vpk'],
                   'Task-resource name inventory belongs to another installed VPK')
        task_resource_names=set(resource_inventory['names'])
        io.require(len(task_resource_names)==len(resource_inventory['names']),
                   'Unique installed animation names required')
        report['task_resource_names_source']=resource_names_ref
        report['task_resource_reader_source']=io.pin(inspect.getfile(selected_task_reader('resources')))
        report['requested_task_resource_indices']=args.task_resource_indices
    if args.task_context:
        report['task_context_source']=io.pin(inspect.getfile(selected_task_reader('context')))
    if args.task_wire_state:
        report['task_wire_state_source']=io.pin(inspect.getfile(selected_task_reader('wire')))
    if args.task_mask_bindings:
        io.require(len(actors)==1,'Task-mask metadata requires one explicit actor')
        report['task_mask_reader_source']=io.pin(inspect.getfile(selected_task_reader('masks')))
    if args.task_pose_cache:
        io.require(len(actors)==1,'Task pose-cache requires one explicit actor')
        report['task_pose_cache_source']=io.pin(inspect.getfile(selected_task_reader('cache')))
    prediction_control_record={}
    if console_control is not None:
        report['demo_prediction_control']=prediction_control_record
    frame_controls=[]
    report['shutdown_control_source']=io.pin(Path(__file__).with_name('owned_netcon_shutdown_2000943_v1.py'))
    fps_controls=[]
    if args.fps_limit is not None:
        report['owned_fps_limit_controls']=fps_controls
        report['fps_limit_control_source']=io.pin(Path(__file__).with_name('owned_fps_limit_2000943_v1.py'))
    if args.fixed_frame_time is not None:
        report['owned_frame_time_controls']=frame_controls
        report['frame_time_control_source']=io.pin(Path(__file__).with_name('owned_frame_time_2000943_v1.py'))
    if observer_probes:report['observer_probe_plan']=probe_ref
    if points:
        report.update(weapon_probe_plan=weapon_plan_ref,scheduled_weapon_probes=points,
                      requested_probe_classes=args.probe_classes, requested_probe_ticks=args.probe_ticks,
                      weapon_probe_scheduler=io.pin(Path(__file__).with_name('weapon_probe_schedule_2000943_v1.py')))
    if args.run_seconds:
        report.update(running_windows=[],running_metrics=io.pin(Path(__file__).parents[1]/'readonly_pose_metrics_v1.py'))
    log = (args.out/'netcon.private.log').open('w', encoding='utf8')

    def save():
        (args.out/'result.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')

    def send(*commands):
        for command in commands:
            log.write('SENT: '+command+'\n'); log.flush()
            connection.sendall((command+'\n').encode())

    cleanup_disconnect=False

    def read(seconds):
        end = time.monotonic()+seconds; result = ''
        while time.monotonic() < end:
            io.require(process.poll() is None, 'Owned CS2 exited during observation')
            connection.settimeout(min(.2, max(.001, end-time.monotonic())))
            try:
                data = connection.recv(65536)
            except socket.timeout:
                continue
            io.require(bool(data), 'Owned NetCon closed')
            text = data.decode('utf8', 'replace'); log.write(text); log.flush(); result += text
            errors=('FATAL ERROR','NETWORK_DISCONNECT_MESSAGE_PARSE_ERROR')
            if not cleanup_disconnect:errors+=("Netchan 'DEMO' closed unexpectedly:",)
            io.require(not any(s in result for s in errors), 'Native playback failure')
        return result

    try:
        alias.hardlink_to(demo)
        startup = subprocess.STARTUPINFO(); startup.dwFlags = subprocess.STARTF_USESHOWWINDOW; startup.wShowWindow = 0
        launch = [str(exe), '-insecure', '-novid', '-nojoy', '-nosound', '-windowed', '-w', '1136', '-h', '640',
                  '-console', '-netconport', str(PORT)]
        with (args.out/'process.private.log').open('wb') as stream:
            process = subprocess.Popen(launch, cwd=exe.parent, stdout=stream, stderr=subprocess.STDOUT, startupinfo=startup)
        report.update(pid=process.pid, launch=launch); save()
        deadline = time.monotonic()+120
        while time.monotonic() < deadline:
            io.require(process.poll() is None, 'Owned CS2 exited before NetCon')
            try:
                connection = socket.create_connection(('127.0.0.1', PORT), timeout=1)
                break
            except OSError:
                time.sleep(.5)
        io.require(connection is not None, 'NetCon did not become available')
        listeners = [r for r in read_netcon_tcp_rows(PORT) if r['State'] == 'Listen']
        io.require(len(listeners) == 1 and listeners[0]['OwningProcess'] == process.pid, 'Wrong NetCon owner')
        text = ''; deadline = time.monotonic()+120
        while time.monotonic() < deadline:
            send('echo R22_POSE_READY'); text += read(2)
            if 'R22_POSE_READY' in text:
                break
        else:
            raise ValueError('Owned console not ready')
        if args.fixed_frame_time is not None and not args.fixed_frame_time_during_run:
            from .owned_frame_time_2000943_v1 import apply as apply_frame_time
            apply_frame_time(send,read,args.fixed_frame_time,frame_controls);save()
        if args.fps_limit is not None:
            from .owned_fps_limit_2000943_v1 import apply as apply_fps_limit
            apply_fps_limit(send,read,args.fps_limit,fps_controls,restore_original=fps_restore_original);save()
        if console_control is not None:
            console_control.apply(send,read,prediction_control_record);save()
        start_rate = '0.125' if continuous_opening_probe is not None else '1'
        send('demo_timescale '+start_rate, 'playdemo '+token)
        text = ''; paused = False; deadline = time.monotonic()+180
        while time.monotonic() < deadline:
            text += read(.5)
            if not paused and 'SetIgnorePacketsForResourceLoading(true)' in text:
                send('demo_pause'); paused = True
            if 'Created physics for de_nuke' in text:
                send('demo_pause'); read(5)
                break
        else:
            raise ValueError('Nuke load was not observed')
        observer = reader_class(process)
        report['observer_mode_witness']=observer_validator(observer)
        if observer_probes:
            io.require(observer.modules['client.dll']['sha256']==observer_probes['client_sha256'],
                       'Named observer model profile differs from the loaded client')
        if map_models:
            io.require(observer.modules['client.dll']['sha256']==map_models['client_sha256'],
                       'Static-model native profile differs from loaded current client')
        report.update(modules=observer.modules, process_birth_filetime=observer.birth,
                      static_candidates=observer.report_ref, state='observing'); save()
        if continuous_opening_probe is not None:
            report['continuous_opening'] = dict(rows=[], seek_commands=0)
            continuous_opening_probe(observer, actors, send, read, report['continuous_opening'], save)
            schedule = []
        else:
            schedule=([(p['tick'],m,p) for m in args.observer_modes for p in points] if points else
                      [(t,m,None) for m in args.observer_modes for t in args.ticks])
        for target,mode,point in schedule:
            if point:
                actors={point['pawn']:point['pawn_wire_handle']}
                args.follow_player=point['player']
            seek_labels=[];actual=None
            for seek_attempt in range(5 if args.exact_seek else 1):
                opening=args.opening_tick
                preroll_start=max(opening,target-args.observer_preroll_ticks)if args.observer_preroll_ticks else None
                if preroll_start is not None:
                    destinations=[opening,preroll_start] if preroll_start>opening else [opening]
                else:
                    destinations=[opening,target] if args.exact_seek else [target]
                for destination in destinations:
                    if args.exact_seek:
                        send('demo_timescale '+str(args.seek_timescale),'demo_goto '+str(destination)+' 0 1')
                    else:
                        send('demo_timescale '+str(args.seek_timescale), 'demo_gototick '+str(destination), 'demo_resume')
                    if args.exact_seek and opening==0 and exact_seek_waiter is not None:
                        witness = exact_seek_waiter(send, read, destination)
                        report.setdefault('exact_seek_fences', []).append(witness)
                        continue
                    text = ''; deadline = time.monotonic()+30
                    while time.monotonic() < deadline:
                        text += read(.05)
                        if re.search(rf'finished at tick {destination}\b', text):
                            break
                        if (args.exact_seek and exact_seek_waiter is not None and
                                re.search(rf'Demo paused at engine time [^,\r\n]+, demo tick {destination}\b', text)):
                            # Normal completion remains the primary route. The
                            # fallback is for an explicit paused-at-destination
                            # message when the skip acknowledgement is absent.
                            witness = exact_seek_waiter(send, read, destination)
                            report.setdefault('exact_seek_fences', []).append(witness)
                            break
                    else:
                        raise ValueError('Missing seek acknowledgement '+str(destination))
                send('demo_pause');read(.3)
                if args.follow_player:
                    if len(actors)==1:
                        from .follow_observer_target_v1 import follow
                        follow_selection=follow(send,read,observer.observer_target,player=args.follow_player,
                            mode=mode,wire=next(iter(actors.values())),trace=report.setdefault('follow_attempts',[]),
                            controller_index=next(r['controller']for r in plan['roster']if r['pawn']==point['pawn'])if points else None)
                        report['follow_selector']=io.pin(Path(__file__).with_name('follow_observer_target_v1.py'))
                    else:
                        send('spec_player "'+args.follow_player+'"');read(.1)
                        send('spec_mode '+str(mode));read(.1)
                preroll_witness=None
                if preroll_start:
                    from .observer_preroll_2000943_v1 import advance_followed as default_advance,PrerollStartMismatch
                    from .normal_step_preroll_2000946_v2 import PrerollTargetMismatch
                    advance_followed=preroll_runner or default_advance
                    io.require(len(actors)==1,'Observer preroll requires exactly one selected pawn')
                    try:
                        preroll_witness=advance_followed(send,read,observer.observer_target,observer.demo_clock,
                            start=preroll_start,target=target,mode=mode,wire=next(iter(actors.values())),rate=args.seek_timescale)
                    except (PrerollStartMismatch,PrerollTargetMismatch) as error:
                        report.setdefault('preroll_start_refusals',[]).append(dict(target=target,mode=mode,
                            attempt=seek_attempt,witness=error.witness));save();continue
                # Camera changes settle while network playback is already frozen.
                read(.1)
                if args.settle:
                    read(args.settle)
                send('demo_marktick'); label_text = read(.4)
                labels = re.findall(r'Marked tick (\d+) in', label_text)
                io.require(len(labels) == 1, 'One paused console label required')
                actual = int(labels[0]);seek_labels.append(actual)
                if not args.exact_seek or actual==target:break
            io.require(not preroll_start or preroll_witness is not None,'No exact normal preroll succeeded within the existing seek-attempt limit')
            before = observer.clock()
            io.require(not args.exact_seek or actual==target,'Exact seek label differs: '+str(actual)+' versus '+str(target))
            sample = dict(requested_tick=target, actual_paused_console_label=actual,
                          requested_observer_mode=mode,before_clock=before, actors=[], scene_metadata=[], scene_errors=[], errors=[])
            if point:sample['source_weapon_probe']=point
            if preroll_witness:sample['observer_preroll_witness']=preroll_witness
            if args.follow_player and len(actors)==1:sample['follow_selection']=follow_selection
            sample['seek_attempt_labels']=seek_labels
            if observer_probes:
                sample['observer_models']=[];sample['observer_model_errors']=[]
                for probe in observer_probes['entities']:
                    try:
                        first=observer.observer_model_entity(probe['index'],probe['wire_handle'],observer_probes)
                        second=observer.observer_model_entity(probe['index'],probe['wire_handle'],observer_probes)
                        io.require(first==second,
                                   'Named observer model identity changed')
                        sample['observer_models'].append(dict(two_pass_equal=True,**first))
                    except (ValueError,OSError) as error:
                        sample['observer_model_errors'].append(dict(**probe,error=str(error)))
            if map_models:
                sample.update(map_models=[],expected_absent_models=[],native_absence_checks=[],map_model_errors=[])
                for binding in map_models['entities']:
                    events=[e for e in binding['source_events'] if not e['checkpoint'] and e['tick']<=actual]
                    if not events or events[-1]['kind']=='delete':
                        sample['expected_absent_models'].append(binding['index'])
                        try:sample['native_absence_checks'].append(observer.source_generation_presence(binding['index'],binding['wire_handle']))
                        except (ValueError,OSError) as error:sample['map_model_errors'].append(dict(index=binding['index'],error=str(error)))
                        continue
                    try:
                        first=observer.static_model_entity(binding['index'],binding['wire_handle'],map_models['native_vtables'])
                        second=observer.static_model_entity(binding['index'],binding['wire_handle'],map_models['native_vtables'])
                        io.require(first==second,'Static model changed across paired reads')
                        sample['map_models'].append(dict(two_pass_equal=True,expected_model=binding['expected_model_name'],
                                                         model_matches_expected=first['model_name']==binding['expected_model_name'],**first))
                    except (ValueError,OSError) as error:
                        sample['map_model_errors'].append(dict(index=binding['index'],error=str(error)))
            try:
                sample['demo_player_before'] = observer.demo_clock()
                report['runtime_candidates'] = observer.runtime_ref
            except (ValueError,OSError) as error:
                sample['runtime_read_error'] = str(error)
            try:
                sample['observer_target'] = observer.observer_target()
            except (ValueError,OSError) as error:
                sample['observer_read_error'] = str(error)
            for index, handle in sorted(actors.items()):
                if args.body_lifecycle:
                    snapshot=lifecycle_module.snapshot
                    sample.setdefault('body_lifecycle',[]).append(snapshot(observer,index,handle,read_factory=args.task_factory))
                    continue
                try:
                    first = observer.actor_scenes(index, handle)
                    second = observer.actor_scenes(index, handle)
                    sample['scene_metadata'].append(dict(two_pass_equal=first == second, **first))
                except (ValueError, OSError) as error:
                    sample['scene_errors'].append(dict(index=index, source_wire_handle=handle, error=str(error)))
                try:
                    cached=None;pose_read_refusals=[]
                    for attempt in range(20):
                        try:
                            if args.fast and cached is None:cached=observer.actor_once(index,handle)
                            value=observer.fast_actor(cached) if args.fast else observer.actor(index,handle)
                            value['animation']=observer.animation_state(value)
                            if args.task_wire_state:
                                task_wire_state=selected_task_reader('wire')
                                value['task_wire_state']=task_wire_state(observer,value,read_data=args.task_wire_data)
                            if args.task_context:
                                task_context=selected_task_reader('context')
                                value['task_serialization_context']=task_context(observer,value)
                                if args.task_pose_cache:
                                    task_pose_cache=selected_task_reader('cache')
                                    value['task_pose_cache']=task_pose_cache(observer,value,value['task_serialization_context'])
                                if args.task_mask_bindings:
                                    task_masks=selected_task_reader('masks')
                                    value['task_mask_bindings']=task_masks(observer,value,value['task_serialization_context'])
                                if args.task_resources:
                                    task_resources=selected_task_reader('resources')
                                    value['task_resources']=task_resources(observer,value,value['task_serialization_context'],
                                        task_resource_names,args.task_resource_indices)
                            if args.weapon_state:
                                value['native_weapon_state']=state_reader(observer,value)
                            if args.weapon_identity:
                                weapon_identity=selected_task_reader('identity')
                                value['native_weapon_identity']=weapon_identity(observer,value)
                            if point:
                                from .weapon_probe_schedule_2000943_v1 import require_probe_actor
                                require_probe_actor(point,value)
                            value['pose_read_attempts']=attempt+1
                            value['pose_read_refusals']=list(pose_read_refusals)
                            break
                        except ValueError as error:
                            pose_read_refusals.append(str(error))
                            if not retryable_pose_error(error)or attempt==19:raise
                            time.sleep(.01)
                    sample['actors'].append(value)
                except (ValueError, OSError) as error:
                    sample['errors'].append(dict(index=index, source_wire_handle=handle, error=str(error)))
            if not args.skip_owner_inventory:
                try:
                    readable={value['index']:value['source_wire_handle'] for value in sample['actors']}
                    sample['owner_inventory_selected_pawns']=sorted(readable)
                    sample['owner_inventory_excluded_pawns']=sorted(set(actors)-set(readable))
                    io.require(readable,'No readable living actors for owner inventory')
                    for inventory_attempt in range(8 if args.paired_owner_inventory else 1):
                        inventory=observer.owned_model_inventory(readable)
                        if not args.paired_owner_inventory:break
                        paired=observer.owned_model_inventory(readable)
                        if paired==inventory:break
                        read(.05)
                    io.require(not args.paired_owner_inventory or paired==inventory,'Owned model inventory did not settle across paired reads')
                    sample['owned_model_inventory']=inventory
                    sample['owner_inventory_two_pass_equal']=args.paired_owner_inventory
                    sample['owner_inventory_read_attempts']=inventory_attempt+1
                except (ValueError, OSError) as error:
                    sample['owned_model_inventory_error'] = str(error)
            if args.hud_pose_links:
                try:
                    io.require(len(sample['actors'])==1 and sample.get('owner_inventory_two_pass_equal'),
                               'HUD poses need the requested actor and paired inventory')
                    sample['hud_pose_links']=hud_reader(observer,sample['actors'][0],sample['owned_model_inventory'])
                except (ValueError,OSError) as error:
                    sample['hud_pose_links_error']=str(error)
            if paused_render_probe is not None:
                io.require(args.exact_seek and not args.run_seconds and mode == IN_EYE and len(sample['actors']) == 1,
                           'Render probe requires one exact paused in-eye actor')
                sample['render_probe'] = paused_render_probe(process, send, read, actual)
            after = observer.clock()
            try:
                sample['demo_player_after'] = observer.demo_clock()
            except (ValueError,OSError) as error:
                sample['demo_player_after_error'] = str(error)
            if args.follow_player and len(actors)==1:
                sample['observer_target_after']=observer.observer_target()
                for value in sample['actors']:
                    require_follow_target(sample.get('observer_target',{}),sample['observer_target_after'],mode,value)
                sample['observer_target_bracketed']=bool(sample['actors'])
            send('demo_marktick'); end_text = read(.3)
            end_labels = re.findall(r'Marked tick (\d+) in', end_text)
            sample.update(after_clock=after, console_label_stable=end_labels == [str(actual)],
                          raw_tick_candidate_stable=before['tick_candidate'] == after['tick_candidate'],
                          limitations='Paused cached poses only; renderer submission, visibility and exact packet/animation phase remain unqualified.')
            report['samples'].append(sample); save()
            if args.hud_pose_links:
                io.require(sample.get('hud_pose_links',{}).get('two_pass_equal'),
                           'Requested HUD poses were not collected: '+str(sample.get('hud_pose_links_error')))
            if args.paired_owner_inventory:
                io.require(sample.get('owner_inventory_two_pass_equal') and not sample.get('owned_model_inventory_error'),
                           'Requested paired owner inventory was not collected: '+str(sample.get('owned_model_inventory_error')))
            if observer_probes:
                io.require(len(sample['observer_models'])==len(observer_probes['entities']) and
                           not sample['observer_model_errors'],'Requested named observer model probes were not collected')
            if args.weapon_state or args.weapon_identity:
                io.require(len(sample['actors'])==len(actors) and not sample['errors'],
                           'Requested native weapon-state witness was not collected: '+str(sample['errors']))
            if args.follow_player:
                io.require(sample.get('observer_target',{}).get('mode')==mode,
                           'Requested observer mode was not observed')
            if args.body_lifecycle:
                io.require(len(sample.get('body_lifecycle',[]))==len(actors)and sample['console_label_stable'],
                           'Complete exact paused lifecycle metadata required')
            if args.run_seconds and args.body_lifecycle:
                running=lifecycle_module.running
                window=dict(requested_tick=target,paused_start_label=actual,rows=[],timescale=args.run_timescale,
                            wall_seconds=args.run_seconds,sample_limit=args.run_sample_limit)
                report['running_windows'].append(window)
                running(observer,actors,send,read,window,save)
                continue
            if args.run_seconds:
                duration = args.run_seconds if run_seconds_by_tick is None else run_seconds_by_tick[target]
                io.require(sample.get('demo_player_before',{}).get('normalized_tick_readonly_candidate')==actual==
                           sample.get('demo_player_after',{}).get('normalized_tick_readonly_candidate') and
                           sample['console_label_stable'], 'Running window needs a console-calibrated starting playhead')
                index,handle=next(iter(actors.items()))
                window=dict(requested_tick=target,paused_start_label=actual,rows=[],refusals={},
                            refusal_examples=[],timescale=args.run_timescale,wall_seconds=duration,
                            renderer_submission_qualified=False,native_animation_phase_qualified=False)
                report['running_windows'].append(window)
                if args.fixed_frame_time_during_run:
                    from .owned_frame_time_2000943_v1 import apply as apply_frame_time
                    apply_frame_time(send,read,args.fixed_frame_time,frame_controls)
                    window['frame_time_control'] = frame_controls[-1]
                    io.require(observer.demo_clock()['normalized_tick_readonly_candidate']==actual,
                               'Frame-time setup changed the exact paused playhead')
                cached=None;local=None;previous=None;previous_tick=None;previous_frame=None
                if prepare_running_actor is not None:
                    cached, window['preobserved_weapon'] = prepare_running_actor(observer, index, handle)
                    io.require(observer.demo_clock()['normalized_tick_readonly_candidate'] == actual,
                               'Weapon model preparation changed the exact paused playhead')
                label_tracker=LabelPoseTracker()
                refused=collections.Counter();send('demo_timescale '+str(args.run_timescale),'demo_resume')
                begin=time.monotonic();deadline=begin+duration
                while time.monotonic()<deadline and len(window['rows'])<args.run_sample_limit:
                    try:
                        clock_before=observer.demo_clock()
                        follow_before=observer.observer_target(local);local=follow_before['local']
                        io.require(follow_before.get('target_wire_handle')==handle,'Running observer is not following the selected source pawn')
                        if cached is None:
                            cached=observer.actor_once(index,handle)
                        value=observer.fast_actor(cached)
                        follow_after=observer.observer_target(local)
                        io.require(follow_after.get('target_full_handle')==value['pawn_full_handle']==follow_before.get('target_full_handle'),
                                   'Running observer target changed across pose observation')
                        clock_after=observer.demo_clock()
                        tick=clock_before['normalized_tick_readonly_candidate']
                        io.require(tick==clock_after['normalized_tick_readonly_candidate'],
                                   'Demo label changed across running pose observation')
                        frame=value['raw_clock']['frame_candidate']
                        if (tick,frame)!=(previous_tick,previous_frame):
                            row=compact_pose(value,previous)
                            if prepare_running_actor is not None:
                                row['pawn_scene_origin'] = value['pawn']['scene_origin']
                                row['weapon_scene_origin'] = value['weapon']['scene_origin']
                            if args.gait_joints and tick != previous_tick:
                                row['gait_joint_positions'] = gait_joint_positions(value['pawn'])
                            if args.named_joints and tick != previous_tick:
                                names = sorted(JOINTS.intersection(value['pawn']['names']))
                                row['named_joint_positions'] = joint_positions(value['pawn'], names)
                            if args.label_boundaries:
                                boundary=label_tracker.observe(value,tick)
                                if boundary is not None:row['label_boundary']=boundary
                            row.update(demo_label=tick,client_frame=frame,
                                       elapsed_wall_seconds=round(time.monotonic()-begin,6),
                                       previous_demo_label=previous_tick,
                                       client_tick=value['raw_clock']['tick_candidate'],
                                       observer_target_bracketed=True)
                            window['rows'].append(row)
                            previous=value;previous_tick=tick;previous_frame=frame
                    except (ValueError,OSError) as error:
                        message=str(error);refused[message]+=1
                        if len(window['refusal_examples'])<10:
                            window['refusal_examples'].append(message)
                        if 'lifetime changed' in message or 'model identity/count changed' in message:
                            cached=None
                        if 'observer' in message.lower():
                            local=None
                    # Serialize the growing report only after pausing.
                    # In-window JSON checkpoints can skip native labels.
                    time.sleep(.002)
                send('demo_pause');read(.3)
                end_before=observer.demo_clock();send('demo_marktick');end_text=read(.3);end_after=observer.demo_clock()
                end_labels=re.findall(r'Marked tick (\d+) in',end_text)
                window.update(refusals=dict(refused),paused_end_clock_before=end_before,paused_end_clock_after=end_after,
                              paused_end_console_labels=[int(x) for x in end_labels],
                              actual_wall_seconds=round(time.monotonic()-begin,6),sample_limit=args.run_sample_limit,
                              sample_limit_reached=len(window['rows'])>=args.run_sample_limit,
                              paused_end_clock_matches_console=len(end_labels)==1 and
                              end_before['normalized_tick_readonly_candidate']==int(end_labels[0])==
                              end_after['normalized_tick_readonly_candidate'])
                if args.fixed_frame_time_during_run:
                    from .owned_frame_time_2000943_v1 import restore as restore_frame_time
                    restore_frame_time(send,read,[window['frame_time_control']])
                save()
                io.require(window['rows'] and window['paused_end_clock_matches_console'],
                           'Running window needs accepted poses and a console-calibrated ending playhead')
        report['state'] = 'observations_collected'
    except Exception as error:
        report['state'] = 'failed'; report['failures'].append(str(error))
    finally:
        if observer:
            report['process_memory_reads'] = observer.read_count
            observer.close()
        if console_control is not None and prediction_control_record:
            try:
                io.require(process is not None and process.poll()is None and connection is not None,
                           'Owned client unavailable for demo-prediction restoration')
                console_control.restore(send,read,prediction_control_record)
            except Exception as error:
                report['state']='failed';report['failures'].append('Demo-prediction restoration: '+str(error))
            report['demo_prediction_control_restored']=prediction_control_record.get('restored',False);save()
        if frame_controls:
            pending = [record for record in frame_controls if not record['restored']]
            if pending:
                try:
                    io.require(process is not None and process.poll()is None and connection is not None,
                               'Owned client unavailable for frame-time restoration')
                    from .owned_frame_time_2000943_v1 import restore as restore_frame_time
                    restore_frame_time(send,read,pending)
                except Exception as error:
                    report['state']='failed';report['failures'].append('Frame-time restoration: '+str(error))
            report['frame_time_controls_restored']=all(x['restored']for x in frame_controls);save()
        if fps_controls:
            try:
                io.require(process is not None and process.poll()is None and connection is not None,
                           'Owned client unavailable for FPS limit restoration')
                # Measurements are complete. Leave playback after restoring its
                # time mode, then verify the original client FPS setting.
                send('demo_resume');read(.5)
                report['demo_resumed_for_cleanup']=True
                cleanup_disconnect=True
                send('disconnect');read(2)
                report['demo_disconnected_for_fps_restore']=True
                from .owned_fps_limit_2000943_v1 import restore as restore_fps_limit
                restore_fps_limit(send,read,fps_controls)
            except Exception as error:
                report['state']='failed';report['failures'].append('FPS limit restoration: '+str(error))
            report['fps_limit_controls_restored']=all(x['restored']for x in fps_controls);save()
        if process and process.poll() is None:
            report['owned_shutdown']=dict(quit_sent=False,forced_termination=False)
            try:
                from .owned_netcon_shutdown_2000943_v1 import quit_and_wait
                quit_and_wait(process,connection,send,log,report['owned_shutdown'])
            except Exception as error:
                report['owned_shutdown'].update(forced_termination=True,error=str(error))
                report['state']='failed';report['failures'].append('Owned shutdown: '+str(error))
                process.terminate(); process.wait(timeout=20)
        if connection:
            connection.close()
        log.close()
        report.update(owned_process_closed=not process or process.poll() is not None,
                      process_exit_code=process.returncode if process else None,
                      elapsed_seconds=round(time.monotonic()-started, 2),
                      source_unchanged=pin_demo(demo) == demo_ref, runtime_unchanged=io.pin(exe) == exe_ref)
        if process is not None and process.returncode!=0:
            report['state']='failed'
            report['failures'].append('Owned native client exit code: '+str(process.returncode))
        report['shutdown_control_source_unchanged']=io.pin(report['shutdown_control_source']['path'])==report['shutdown_control_source']
        report['adapter_sources_unchanged']=all(io.pin(r['path'])==r for r in [report['reader'],*report['adapter_sources']])
        if not report['adapter_sources_unchanged']:
            report['state']='failed';report['failures'].append('Native reader or adapter changed during capture')
        if not report['shutdown_control_source_unchanged']:
            report['state']='failed';report['failures'].append('Owned shutdown control changed during capture')
        if args.body_lifecycle:
            report['body_lifecycle_source_unchanged']=io.pin(report['body_lifecycle_source']['path'])==report['body_lifecycle_source']
            report['body_lifecycle_dependencies_unchanged']=all(io.pin(r['path'])==r for r in report['body_lifecycle_dependencies'])
            if not report['body_lifecycle_dependencies_unchanged']:
                report['state']='failed';report['failures'].append('Body lifecycle dependency changed during capture')
            if not report['body_lifecycle_source_unchanged']:
                report['state']='failed';report['failures'].append('Body lifecycle reader changed during capture')
        if alias.exists() and os.path.samefile(alias, demo) and pin_demo(alias)['sha256'] == expected_sha:
            subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                            'Remove-Item -LiteralPath $env:POSE_OWNED_ALIAS -ErrorAction Stop'],
                           env={**os.environ, 'POSE_OWNED_ALIAS': str(alias)}, check=True, capture_output=True)
        report['alias_removed'] = not alias.exists(); save()
        if args.observer_preroll_ticks:
            report['observer_preroll_source_unchanged']=io.pin(report['observer_preroll_source']['path'])==report['observer_preroll_source']
            if not report['observer_preroll_source_unchanged']:
                report['state']='failed';report['failures'].append('Observer preroll source changed during capture')
            save()
        if args.fixed_frame_time is not None:
            report['frame_time_source_unchanged']=io.pin(report['frame_time_control_source']['path'])==report['frame_time_control_source']
            if not report['frame_time_source_unchanged']:
                report['state']='failed';report['failures'].append('Frame-time control source changed during capture')
            save()
        if args.fps_limit is not None:
            report['fps_limit_source_unchanged']=io.pin(report['fps_limit_control_source']['path'])==report['fps_limit_control_source']
            if not report['fps_limit_source_unchanged']:
                report['state']='failed';report['failures'].append('FPS limit control source changed during capture')
            save()
        if args.task_context:
            report['task_context_source_unchanged']=io.pin(report['task_context_source']['path'])==report['task_context_source']
            if not report['task_context_source_unchanged']:
                report['state']='failed';report['failures'].append('Task-context reader source changed during capture')
            save()
        if args.task_wire_state:
            report['task_wire_state_source_unchanged']=io.pin(report['task_wire_state_source']['path'])==report['task_wire_state_source']
            if not report['task_wire_state_source_unchanged']:
                report['state']='failed';report['failures'].append('Task wire-state reader changed during capture')
            save()
        if args.task_resources:
            report['task_resource_reader_unchanged']=io.pin(report['task_resource_reader_source']['path'])==report['task_resource_reader_source']
            report['task_resource_names_source_unchanged']=io.pin(report['task_resource_names_source']['path'])==report['task_resource_names_source']
            if not report['task_resource_reader_unchanged']or not report['task_resource_names_source_unchanged']:
                report['state']='failed';report['failures'].append('Task-resource input changed during capture')
            save()
        if args.task_mask_bindings:
            report['task_mask_reader_unchanged']=io.pin(report['task_mask_reader_source']['path'])==report['task_mask_reader_source']
            if not report['task_mask_reader_unchanged']:
                report['state']='failed';report['failures'].append('Task-mask reader source changed during capture')
            save()
        if args.task_pose_cache:
            report['task_pose_cache_source_unchanged']=io.pin(report['task_pose_cache_source']['path'])==report['task_pose_cache_source']
            if not report['task_pose_cache_source_unchanged']:
                report['state']='failed';report['failures'].append('Task pose-cache reader changed during capture')
            save()
        if args.source_weapon_plan:
            report.update(original_source_unchanged=pin_demo(source_plan['source']['path'])==source_plan['source'],
                          source_plan_unchanged=io.pin(args.source_weapon_plan)==boundary_ref)
            save()
    summary = dict(state=report['state'], failures=report['failures'],
                          actor_observations=sum(len(s['actors']) for s in report['samples']),
                          running_observations=sum(len(w['rows']) for w in report.get('running_windows',[])),
                          model_observations=sum(len(s.get('map_models',[])) for s in report['samples']),
                          observer_model_observations=sum(len(s.get('observer_models',[])) for s in report['samples']),
                          report=str(args.out/'result.json'), owned_process_closed=report['owned_process_closed'])
    if continuous_opening_probe is not None:
        summary['continuous_opening_observations'] = len(report.get('continuous_opening', {}).get('rows', []))
    print(json.dumps(summary))
    accepted=any(s['actors'] or s.get('map_models') or s.get('observer_models')or s.get('body_lifecycle') for s in report['samples']) or any(w['rows'] for w in report.get('running_windows',[]))
    accepted = accepted or bool(report.get('continuous_opening', {}).get('rows'))
    return 0 if report['state']=='observations_collected' and accepted else 1


if __name__ == '__main__':
    raise SystemExit(main())

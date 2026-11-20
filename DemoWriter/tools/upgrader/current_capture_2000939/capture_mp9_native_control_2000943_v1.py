"""Owned live current-build weapon controls, numeric only and no injection."""
import argparse
import collections
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import uuid

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..read_netcon_tcp_rows_winapi_v1 import read_netcon_tcp_rows
from .readonly_pose_2000943_v1 import OwnedReader,CHUNKS,number,pointer,resolve,projected_handle
from ..readonly_pose_metrics_v1 import compact_pose
from ..installed_item_models_v1 import weapon_controls


PORT=31397


def selected_weapons(values):
    weapons=['mp9','ak47'] if values is None else values
    io.require(1<=len(weapons)<=16 and len(set(weapons))==len(weapons) and
               all(re.fullmatch(r'[a-z][a-z0-9_]{0,31}',w) for w in weapons),
               'One to sixteen unique console weapon names required')
    return weapons


def runway_commands(runway):
    x,y,z,yaw=runway
    return ['-duck','-forward','-sprint',f'setpos {x:g} {y:g} {z:g}',f'setang 0 {yaw:g} 0']


def movement_extent(rows):
    io.require(len(rows)>=3,'Insufficient genuine movement observations')
    return math.dist(rows[0].get('scene_origin',rows[0]['pawn_root']),
                     rows[-1].get('scene_origin',rows[-1]['pawn_root']))


def contact_targets(observer,local):
    """Read current owned-server player generations; never place a dead target."""
    profile=observer.runtime_profile();chunks=pointer(observer,observer.client+CHUNKS)
    chunk=pointer(observer,chunks);result=[]
    for index in range(1,65):
        record=chunk+112*index;entity=number(observer,record,'Q')
        if not entity or pointer(observer,entity)!=observer.client+profile['controller_vtable_rva']:continue
        controller=number(observer,record+16,'I')
        io.require(resolve(observer,chunks,controller)==(entity,record),'Contact controller generation differs')
        pawn=number(observer,entity+0x92c,'I')
        if pawn==local['pawn_full_handle'] or not 0<pawn<0xfffffffe:continue
        bound=observer.bound_actor(pawn&0x7fff,projected_handle(pawn))
        pose=observer.object_pose(bound['pawn_entity'])
        result.append(dict(index=bound['index'],wire_handle=bound['source_wire_handle'],
            health=bound['health'],scene_origin=pose['scene_origin']))
    return result


def motion_actions(stance_transitions=False,runway=(-1947,-965,-400,0),fire_settle_seconds=0,
                   single_shots=0,melee=False,secondary_shots=0,knife_idle_seconds=0):
    actions=[('forward',['+forward'],['-forward'],1.5),('backward',['+back'],['-back'],1.5),
        ('left',['+left'],['-left'],1),('right',['+right'],['-right'],1),
        ('crouch_forward',['+duck','+forward'],['-forward','-duck'],1.5),
        ('turn',['setang 0 90 0'],[],.7)]
    io.require(type(single_shots) is int and 0<=single_shots<=32,'Bounded single-shot count required')
    io.require(type(secondary_shots) is int and 0<=secondary_shots<=16,'Bounded secondary-attack count required')
    actions.extend([(f'single_fire_{i}',['+attack'],['-attack'],.5) for i in range(single_shots)]
                   if single_shots else [('fire',['+attack'],['-attack'],.3)])
    actions.extend((f'secondary_fire_{i}',['+attack2'],['-attack2'],1.3) for i in range(secondary_shots))
    io.require(math.isfinite(fire_settle_seconds) and 0<=fire_settle_seconds<=2,
               'Bounded fire-to-idle reference pause required')
    if fire_settle_seconds:
        actions.append(('fire_settle',[],[],fire_settle_seconds))
    if not melee:actions.append(('reload',['+reload'],['-reload'],2.5))
    io.require(math.isfinite(knife_idle_seconds) and 0<=knife_idle_seconds<=30,
               'Bounded knife idle control required')
    if knife_idle_seconds:actions.append(('knife_idle',[],[],knife_idle_seconds))
    if stance_transitions:
        for i in range(3):
            actions.extend([(f'transition_reset_{i}',runway_commands(runway),[],.6),
                (f'run_before_crouch_{i}',['+forward'],[],1.5),
                (f'crouch_enter_{i}',['+duck'],[],1), (f'crouch_hold_{i}',[],[],1),
                (f'crouch_exit_{i}',['-duck'],['-forward'],1), (f'transition_idle_{i}',[],[],.5)])
    return actions


def grenade_actions(weapon):
    io.require(re.fullmatch(r'[a-z][a-z0-9_]{0,31}',weapon) is not None,'One console grenade suffix required')
    actions=motion_actions()[:6]
    for mode,buttons in [('strong',['+attack']),('soft',['+attack2']),('lob',['+attack','+attack2'])]:
        actions.extend([(mode+'_knife',['slot3'],[],.6),
            (mode+'_supply',['give weapon_'+weapon],[],.4),
            (mode+'_draw',['slot4'],[],1.5),
            (mode+'_pin',buttons,[],1.4),
            (mode+'_release',['-attack','-attack2'],[],1.2)])
    return actions


def c4_actions(site):
    actions=motion_actions()[:6]
    actions.append(('c4_site',[f'setpos {site[0]:g} {site[1]:g} {site[2]:g}','setang 0 0 0'],[],1))
    for i in range(3):
        actions.extend([(f'plant_abort_{i}',['+attack'],['-attack'],1.2),
                        (f'plant_abort_settle_{i}',[],[],2)])
    for i,wait in enumerate((.86,.90,.94)):
        actions.extend([(f'plant_fast_knife_{i}',['slot3'],[],.6),
                        (f'plant_fast_draw_{i}',['slot5'],[],wait),
                        (f'plant_fast_abort_{i}',['+attack'],['-attack'],1.2),
                        (f'plant_fast_settle_{i}',[],[],2)])
    actions.append(('plant_complete',['+attack'],['-attack'],4.5))
    return actions


def scope_actions(cycles=3,early_draw=False):
    actions=motion_actions()[:6]
    for i in range(cycles):
        if early_draw:
            actions.extend([(f'scope_fast_knife_{i}',['slot3'],[],.4),
                            (f'scope_fast_draw_{i}',['slot1'],[],.75)])
        actions.extend([(f'scope_enter_{i}',['+attack2'],['-attack2'],.8),
                        (f'scoped_fire_{i}',['+attack'],['-attack'],2),
                        (f'scope_settle_{i}',[],[],1)])
    return actions


def main(argv=None, *, reader_class=OwnedReader, capture_family='2000943',
         lifecycle_runner=None, adapter_source=None, control_runner=None, maxplayers=None,
         recording_kind='sourcetv', prepare_runner=None):
    io.require(maxplayers is None or type(maxplayers)is int and 1<=maxplayers<=64,
               'One to64 owned-server slots required')
    io.require(recording_kind in ('sourcetv','client'),'Explicit owned recording kind required')
    record_start='tv_record'if recording_kind=='sourcetv'else'record'
    record_stop='tv_stoprecord'if recording_kind=='sourcetv'else'stop'
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--motion',action='store_true',help='Record genuine MP9 movement, aim, fire and reload controls')
    parser.add_argument('--aim-lifecycle-control',action='store_true',help='Record owned CT AWP/knife state across a restart and death/respawn')
    parser.add_argument('--weapons',nargs='+',help='Console suffixes such as awp; with --motion, exercise each requested weapon')
    parser.add_argument('--redraws',type=int,choices=range(6),default=0,help='Repeat knife-to-primary redraw controls up to five times')
    parser.add_argument('--redraw-after-shot',action='store_true',help='Fire once immediately before each requested knife/primary redraw')
    parser.add_argument('--team',type=int,choices=[2,3],default=3,help='Control team: 2=T, 3=CT; match the restored arm rig')
    parser.add_argument('--stance-transitions',action='store_true',help='With motion, record three running crouch-enter/hold/exit cycles')
    parser.add_argument('--crouched-redraws',type=int,choices=range(6),default=0,help='Additional moving crouched knife-to-primary controls')
    parser.add_argument('--running-redraws',type=int,choices=range(6),default=0,help='Additional standing running knife-to-primary controls')
    parser.add_argument('--walking-redraws',type=int,choices=range(17),default=0,help='Up to sixteen walking knife-to-primary controls for transition calibration using the installed default Shift command')
    parser.add_argument('--verify-runway',action='store_true',help='Verify a level five-second movement route before collecting transition controls')
    parser.add_argument('--vary-draw-phase',action='store_true',help='Counterbalance moving-draw approach durations over five gait phases')
    parser.add_argument('--draw-view-turn',type=float,default=0,help='Turn view by up to30degrees during each draw to sample ordinary turning motion')
    parser.add_argument('--fire-settle-seconds',type=float,default=0,
                        help='Observe up to two seconds of fire-to-idle before reloading')
    parser.add_argument('--normal-reload',action='store_true',
                        help='Release reload after 50ms while continuing numeric observation, avoiding hold-to-stealth reload')
    parser.add_argument('--single-shots',type=int,choices=range(33),default=0,
                        help='With motion, replace held fire with up to 32 separate presses to exercise last-bullet selection')
    parser.add_argument('--secondary-shots',type=int,choices=range(17),default=0,
                        help='With motion, collect up to 16 separate secondary attack presses')
    parser.add_argument('--knife-contact-control',action='store_true',
                        help='Place a fresh stopped enemy bot before each default CT knife press; audit actual contact from SourceTV')
    parser.add_argument('--knife-contact-facing',choices=('back','front'),default='back',
                        help='For front contact controls, place the attacker on the opposite side of the stopped bot')
    parser.add_argument('--knife-world-control',action='store_true',
                        help='Before each knife press crouch and look down at the floor; audit world-hit cooldowns')
    parser.add_argument('--knife-idle-seconds',type=float,default=0,
                        help='With default knife motion controls, observe up to30seconds of uninterrupted idle')
    parser.add_argument('--grenade-control',action='store_true',
                        help='Record strong, soft and combined-button grenade draws, held pins and throws')
    parser.add_argument('--consume-grenades',action='store_true',help='Set and verify finite grenade ammo for actual weapon-deletion controls')
    parser.add_argument('--grenade-knife-only',action='store_true',help='Drop the owned CT pistol before grenade controls so consumption returns to the knife')
    parser.add_argument('--c4-control',action='store_true',help='Record idle/fast-redraw cancelled plants and one complete plant')
    parser.add_argument('--c4-site',type=float,nargs=3,help='Source-derived current-map bombsite position for C4 control')
    parser.add_argument('--knife-variant',type=int,help='Acquire one installed economy knife with subclass_create')
    parser.add_argument('--knife-deploy-control',action='store_true',help='Knife movement, idle and redraws without attacks')
    parser.add_argument('--scope-control',action='store_true',help='AWP scope/shot/return controls')
    parser.add_argument('--scope-cycles',type=int,default=3,help='Three to five AWP scope/shot repeats')
    parser.add_argument('--scope-early-draw',action='store_true',help='Hold scope input across the AWP deploy cooldown boundary')
    parser.add_argument('--draw-switch-control',action='store_true',help='Record graph-family rapid draw/switch inputs for offline qualification')
    parser.add_argument('--action-switch-control',action='store_true',help='Record source fire/reload/knife-action switch calibration')
    from ..action_switch_matrix_v1 import CASE_NAMES
    parser.add_argument('--action-switch-cases',nargs='+',choices=CASE_NAMES,
                        help='Optional explicit action/family subset; each requested case still needs all repeats and source verification')
    parser.add_argument('--return-reload-control',action='store_true',help='Reload at three compiled fire-return offsets, repeated independently')
    parser.add_argument('--switch-dwell',type=float,default=.125)
    parser.add_argument('--switch-repeats',type=int,default=3)
    parser.add_argument('--switch-include-c4',action='store_true',help='Include embedded C4 in stationary draw-switch calibration')
    parser.add_argument('--switch-phase',choices=('draw','return','idle'),default='draw',help='Source-verified outgoing draw, draw-return or settled-idle phase')
    parser.add_argument('--stationary-c4-ak-grip-control',action='store_true',help='Record stationary idle-C4 to AK switches with explicit view history')
    parser.add_argument('--stationary-view-history',type=float,nargs=4,metavar=('PITCH0','YAW0','PITCH1','YAW1'),
                        help='Bounded initial/final console view request; resulting source angles still require verification')
    parser.add_argument('--stationary-prime-exact',action='store_true',help='Use native setang_exact for the initial orientation only; verify resulting body yaw')
    parser.add_argument('--stationary-view-input',choices=('setang','yaw'),default='setang',help='Final view request through the server command or normal client mouse-yaw action')
    parser.add_argument('--stationary-yaw-scale',type=float,help='Expected unchanged m_yaw*sensitivity for the normal yaw action')
    args=parser.parse_args(argv);fresh_directory(args.out)
    weapons=selected_weapons(args.weapons)
    io.require(not args.aim_lifecycle_control or (weapons==['awp']and args.team==3 and not any((args.motion,
        args.draw_switch_control,args.action_switch_control,args.return_reload_control,args.stationary_c4_ak_grip_control,
        args.redraws,args.crouched_redraws,args.running_redraws,args.walking_redraws,args.grenade_control,
        args.c4_control,args.scope_control,args.knife_variant))), 'Aim lifecycle control requires one stationary CT AWP control')
    catalog=weapon_controls(weapons,knife_variant=args.knife_variant);controls={w['weapon']:w for w in catalog['weapons']}
    switch_plan=None;switch_plan_name=None
    io.require(sum((args.draw_switch_control,args.action_switch_control,args.return_reload_control,args.stationary_c4_ak_grip_control))<=1,'Select one calibration mode')
    io.require((args.stationary_view_history is not None)==args.stationary_c4_ak_grip_control,
               'Stationary view history requires the explicit C4/AK grip control')
    io.require(not args.stationary_prime_exact or args.stationary_c4_ak_grip_control,
               'Exact orientation prime requires the stationary C4/AK control')
    io.require((args.stationary_yaw_scale is not None)==(args.stationary_view_input=='yaw')and
               (args.stationary_view_input=='setang'or args.stationary_c4_ak_grip_control),
               'Client yaw input and scale require the stationary C4/AK control')
    if args.draw_switch_control or args.action_switch_control or args.return_reload_control or args.stationary_c4_ak_grip_control:
        io.require(len(weapons)==1 and controls[weapons[0]]['gear_slot']=='primary' and args.team==2 and not any((args.motion,args.redraws,args.crouched_redraws,
            args.running_redraws,args.walking_redraws,args.single_shots,args.secondary_shots,args.scope_control,
            args.grenade_control,args.c4_control,args.knife_variant)), 'Draw-switch control needs a stationary T with one initial primary gun')
        if args.stationary_c4_ak_grip_control:
            from ..stationary_c4_ak_grip_control_v1 import plan
            io.require(args.switch_include_c4,'Stationary C4/AK control requires native spawn C4 supply')
            switch_plan=plan(args.team,weapons[0],args.stationary_view_history,repeats=args.switch_repeats,
                             prime_exact=args.stationary_prime_exact,view_input=args.stationary_view_input,
                             yaw_scale=args.stationary_yaw_scale)
            switch_plan_name='stationary_c4_ak_grip_control_v1.py'
        elif args.draw_switch_control:
            from ..draw_switch_matrix_v1 import plan
            switch_plan=plan(args.team,args.switch_dwell,args.switch_repeats,include_c4=args.switch_include_c4,gun=weapons[0],phase=args.switch_phase)
            switch_plan_name='draw_switch_matrix_v1.py'
        elif args.action_switch_control:
            from ..action_switch_matrix_v1 import plan
            io.require(not args.switch_include_c4,'Action-switch calibration does not include C4')
            switch_plan=plan(args.team,args.switch_dwell,args.switch_repeats,gun=weapons[0],requested_cases=args.action_switch_cases)
            switch_plan_name='action_switch_matrix_v1.py'
        else:
            from ..return_reload_matrix_v1 import plan
            io.require(not args.switch_include_c4,'Reload-return calibration does not include C4')
            switch_plan=plan(args.team,args.switch_repeats,gun=weapons[0])
            switch_plan_name='return_reload_matrix_v1.py'
    io.require(not args.switch_include_c4 or switch_plan,'C4 switch option requires draw-switch control')
    io.require(args.switch_phase=='draw'or args.draw_switch_control,'A non-default switch phase requires draw-switch control')
    io.require(not args.action_switch_cases or args.action_switch_control,'Action-switch cases require action-switch control')
    io.require(not args.scope_control or (args.motion and weapons==['awp'] and not args.single_shots
        and not args.secondary_shots and not args.knife_deploy_control and 3<=args.scope_cycles<=5),'Scope control requires one AWP with three to five repeats and no other shot inputs')
    io.require(not args.scope_early_draw or args.scope_control,'Early scope needs the scope control')
    io.require(not args.knife_deploy_control or (args.motion and weapons in (['knife'],['knife_t'])
        and not args.single_shots and not args.secondary_shots and not args.knife_contact_control
        and not args.knife_world_control and args.redraws>=3),'Knife deploy control needs one knife, three redraws and no attacks')
    io.require(not args.c4_control or (args.motion and weapons==['c4'] and args.team==2
        and not args.grenade_control and not args.single_shots and not args.secondary_shots
        and not args.redraws and not args.knife_idle_seconds and args.c4_site is not None
        and all(math.isfinite(x) and abs(x)<16384 for x in args.c4_site)),
        'C4 plant control requires T, one C4, motion and a bounded explicit bombsite')
    io.require(args.c4_control or args.c4_site is None,'C4 site needs an explicit plant control')
    io.require(not args.grenade_control or (args.motion and len(weapons)==1
        and controls[weapons[0]]['gear_slot']=='grenade' and not args.single_shots and not args.secondary_shots
        and not args.fire_settle_seconds and not args.knife_idle_seconds),
        'Grenade control requires one grenade with motion and no gun/knife action flags')
    io.require(not args.consume_grenades or args.grenade_control,'Finite grenade supply requires a grenade control')
    io.require(not args.grenade_knife_only or(args.consume_grenades and args.team==3),'Knife return requires a finite-ammo CT grenade control')
    io.require(not args.knife_contact_control or (args.motion and weapons==['knife'] and args.team==3
        and args.single_shots>0 and args.secondary_shots>0),
        'Knife contact control requires CT, --motion, --weapons knife and both attack counts')
    io.require(not args.knife_world_control or (not args.knife_contact_control and args.motion
        and weapons==['knife'] and args.single_shots>0 and args.secondary_shots>0),
        'World contact requires separate default-knife controls and both attack counts')
    io.require(not args.knife_idle_seconds or args.motion and weapons in (['knife'],['knife_t']),
        'Idle control requires default knife motion inputs')
    io.require(math.isfinite(args.draw_view_turn) and abs(args.draw_view_turn)<=30,'Bounded draw view turn required')
    io.require(not args.stance_transitions or args.motion,'Stance transitions require motion controls')
    io.require(not args.redraw_after_shot or args.redraws>0,'Shot/redraw control requires a redraw count')
    io.require(not (args.normal_reload or args.fire_settle_seconds or args.single_shots or args.secondary_shots) or args.motion,
               'Action timing controls require --motion')
    motion_actions(args.stance_transitions,fire_settle_seconds=args.fire_settle_seconds,
                   single_shots=args.single_shots,secondary_shots=args.secondary_shots,
                   knife_idle_seconds=args.knife_idle_seconds)
    motion_weapons=weapons if args.weapons is not None else ['mp9']
    existing=subprocess.run(['powershell.exe','-NoProfile','-Command',
                             'if(Get-Process cs2 -ErrorAction SilentlyContinue){exit 1}'],capture_output=True)
    io.require(existing.returncode==0 and not any(r['State']=='Listen' for r in read_netcon_tcp_rows(PORT)),
               'Another native session owns the lane/port')
    args.out.mkdir();exe=io.GAME/'bin/win64/cs2.exe';exe_ref=io.pin(exe)
    record_name='codex_weapon_control_'+uuid.uuid4().hex
    staged_record=io.GAME/'csgo'/(record_name+'.dem')
    io.require(not staged_record.exists(),'Fresh owned relative recorder filename required')
    record_path=args.out/'source-control';process=None;connection=None;observer=None
    import inspect
    report=dict(schema='native-weapon-idle-control.'+capture_family+'.v1',producer=io.pin(__file__),runtime=exe_ref,
                reader=io.pin(inspect.getfile(reader_class)),state='starting',
                frames_saved=0,dll_injection=False,process_memory_writes=0,engine_function_calls=0,
                samples=[],refusals=[],conversion_qualified=False,native_phase_qualified=False)
    if args.aim_lifecycle_control:
        if lifecycle_runner is None:
            from .aim_lifecycle_control_2000943_v1 import run as lifecycle_runner
        report['aim_lifecycle_source']=io.pin(inspect.getfile(lifecycle_runner))
    report['adapter_source']=io.pin(adapter_source)if adapter_source is not None else None
    report['custom_control_source']=io.pin(inspect.getfile(control_runner))if control_runner is not None else None
    report['custom_prepare_source']=io.pin(inspect.getfile(prepare_runner))if prepare_runner is not None else None
    report['shutdown_source']=io.pin(Path(__file__).with_name('owned_netcon_shutdown_2000943_v1.py'))
    report.update(motion_requested=args.motion,motion_windows=[],requested_weapons=weapons,requested_team=args.team)
    report.update(stationary_c4_ak_grip_control_requested=args.stationary_c4_ak_grip_control,
                  stationary_view_history_requested=args.stationary_view_history,
                  stationary_prime_exact_requested=args.stationary_prime_exact,
                  stationary_view_input_requested=args.stationary_view_input,
                  stationary_yaw_scale_requested=args.stationary_yaw_scale)
    report.update(fire_settle_seconds=args.fire_settle_seconds,normal_reload_requested=args.normal_reload)
    report['single_shots_requested']=args.single_shots
    report['secondary_shots_requested']=args.secondary_shots
    report['knife_contact_control_requested']=args.knife_contact_control
    report['knife_contact_facing_requested']=args.knife_contact_facing
    report['knife_world_control_requested']=args.knife_world_control
    report['knife_idle_seconds_requested']=args.knife_idle_seconds
    report['grenade_control_requested']=args.grenade_control
    report.update(c4_control_requested=args.c4_control,c4_site_requested=args.c4_site)
    report.update(knife_variant_requested=args.knife_variant,knife_deploy_control_requested=args.knife_deploy_control)
    report['scope_control_requested']=args.scope_control
    report['scope_cycles_requested']=args.scope_cycles if args.scope_control else None
    report['scope_early_draw_requested']=args.scope_early_draw
    if switch_plan:
        report.update(draw_switch_plan=switch_plan,draw_switch_steps=[],
            action_switch_control_requested=args.action_switch_control,
            return_reload_control_requested=args.return_reload_control,
            draw_switch_plan_producer=io.pin(Path(__file__).parents[1]/switch_plan_name))
    report.update(redraws_requested=args.redraws,redraw_after_shot=args.redraw_after_shot)
    report.update(stance_transitions_requested=args.stance_transitions,crouched_redraws_requested=args.crouched_redraws)
    report['running_redraws_requested']=args.running_redraws
    report['walking_redraws_requested']=args.walking_redraws
    report.update(vary_draw_phase=args.vary_draw_phase,draw_view_turn=args.draw_view_turn)
    report['control_weapon_catalog']=catalog
    log=(args.out/'netcon.private.log').open('w',encoding='utf8');run_started=time.monotonic()

    def save():
        (args.out/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')

    def send(*commands):
        for command in commands:
            log.write('SENT: '+command+'\n');log.flush();connection.sendall((command+'\n').encode())

    def read(seconds):
        end=time.monotonic()+seconds;result=''
        while time.monotonic()<end:
            io.require(process.poll() is None,'Owned control client exited')
            connection.settimeout(min(.2,max(.001,end-time.monotonic())))
            try:data=connection.recv(65536)
            except socket.timeout:continue
            io.require(data,'Owned control NetCon closed')
            text=data.decode('utf8','replace');log.write(text);log.flush();result+=text
            io.require('FATAL ERROR' not in result,'Native control fatal error')
        return result

    try:
        startup=subprocess.STARTUPINFO();startup.dwFlags=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
        launch=[str(exe),'-insecure','-novid','-nojoy','-nosound','-windowed','-w','1136','-h','640','-console','-netconport',str(PORT)]
        if maxplayers is not None:
            launch+=['-maxplayers',str(maxplayers)]
            report['maxplayers_setup']=dict(requested=maxplayers,method='command_line')
        with (args.out/'process.private.log').open('wb') as output:
            process=subprocess.Popen(launch,cwd=exe.parent,stdout=output,stderr=subprocess.STDOUT,startupinfo=startup)
        report.update(pid=process.pid,launch=launch);save()
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            io.require(process.poll() is None,'Control exited before console')
            try:connection=socket.create_connection(('127.0.0.1',PORT),timeout=1);break
            except OSError:time.sleep(.5)
        io.require(connection is not None,'Control console unavailable')
        rows=[r for r in read_netcon_tcp_rows(PORT) if r['State']=='Listen']
        io.require(len(rows)==1 and rows[0]['OwningProcess']==process.pid,'Control console owner differs')
        marker='MP9_CONTROL_'+uuid.uuid4().hex;deadline=time.monotonic()+120;text=''
        while time.monotonic()<deadline:
            send('echo '+marker);text+=read(2)
            if marker in text:break
        else:raise ValueError('Control console not ready')
        send('tv_enable 1','map de_nuke');text='';deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            text+=read(.5)
            if 'Created physics for de_nuke' in text:break
        else:raise ValueError('Control map did not load')
        read(3)
        send('sv_cheats 1','mp_autoteambalance 0','mp_limitteams 0','mp_freezetime 0',
             'mp_ignore_round_win_conditions 1','mp_warmup_end','bot_kick','jointeam '+str(args.team))
        read(3);send('mp_restartgame 1');read(3)
        if args.stationary_view_input=='yaw':
            from ..stationary_c4_ak_grip_control_v1 import verify_yaw_scale
            from . import owned_frame_time_2000943_v1 as console_fence
            report['stationary_yaw_fence_producer']=io.pin(console_fence.__file__)
            report['stationary_yaw_scale_readback']=verify_yaw_scale(send,read,args.stationary_yaw_scale)
            save()
        if args.switch_include_c4:
            # Stationary controls otherwise trigger the server's automatic
            # spawn-AFK bomb drop, independently of weapon switching.
            send('sv_spawn_afk_bomb_drop_time 9999');read(.2)
            send('sv_spawn_afk_bomb_drop_time');response=read(.3)
            io.require(re.search(r'\bsv_spawn_afk_bomb_drop_time\s*=\s*9999(?:\.0+)?\b',response)is not None,
                'Stationary C4 control AFK-drop timeout was not confirmed')
            report['matrix_spawn_afk_bomb_drop_seconds']=9999
            report['matrix_spawn_afk_bomb_drop_readback']=response.splitlines()
        if args.grenade_control:
            send('ff_damage_reduction_grenade_self 0','inferno_damage 0','inferno_damage_ct 0');text=read(.3)
            io.require('Unknown command' not in text,'Grenade self-damage control is unavailable')
            send('ff_damage_reduction_grenade_self','inferno_damage','inferno_damage_ct');text=read(.4)
            io.require('Unknown command' not in text,'Grenade calibration readback is unavailable')
            report['grenade_calibration_cvar_readback']=[line for line in text.splitlines()
                if any(name in line for name in ('ff_damage_reduction_grenade_self','inferno_damage'))]
            io.require(len(report['grenade_calibration_cvar_readback'])>=3,'Grenade calibration readback is missing')
            for name in('ff_damage_reduction_grenade_self','inferno_damage','inferno_damage_ct'):
                io.require(re.search(r'\b'+name+r'\s*=\s*0(?:\.0+)?(?:\s|$)',text)is not None,
                    'Grenade damage setting was not observed at zero: '+name)
            report['grenade_calibration_settings_requested']=dict(ff_damage_reduction_grenade_self=0,inferno_damage=0,inferno_damage_ct=0)
            if args.consume_grenades:
                send('sv_infinite_ammo 0');read(.2);send('sv_infinite_ammo')
                response=read(.3)
                io.require(re.search(r'sv_infinite_ammo\s*=\s*0\b',response) is not None,'Finite ammo readback was not confirmed')
                report['finite_grenade_ammo_readback']=response.splitlines()
        if args.knife_variant is not None:
            send('ent_fire weapon_knife kill','ent_fire weapon_knife_t kill','give weapon_glock','slot2','setang 80 0 0');read(.6)
            send('subclass_create '+str(args.knife_variant));read(.6)
            send('+use','+forward');read(.3);send('-use','-forward');read(.3)
        else:send('give weapon_'+weapons[0]);read(.4)
        send(controls[weapons[0]]['select_command'],'thirdperson');read(2)
        observer=reader_class(process);local=observer.local_player()
        report.update(local_player=local,runtime_candidates=observer.runtime_ref,modules=observer.modules,state='observing')
        if args.grenade_knife_only:
            send('slot2');read(.4)
            pistol=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
            expected_pistols={w['model']for w in weapon_controls(['hkp2000','usp_silencer','glock'])['weapons']}
            io.require(pistol['weapon']['model_name']in expected_pistols,'Pistol must be selected before the owned setup drop')
            # Remove the owned setup pistol before the motion pass can walk
            # over it and pick it back up. These are ordinary local-server
            # entity commands, before recording and with no other players.
            removal=['drop','ent_fire weapon_hkp2000 kill','ent_fire weapon_usp_silencer kill','ent_fire weapon_glock kill','slot3']
            send(*removal);read(.6)
            report['knife_return_setup']=dict(dropped_model=pistol['weapon']['model_name'],commands=['slot2']+removal)
            send(controls[weapons[0]]['select_command']);read(.6)
        if prepare_runner is not None:
            prepare_runner(observer,send,read,report,save)
            io.require(io.pin(report['custom_prepare_source']['path'])==report['custom_prepare_source'],
                       'Custom genuine preparation changed before recording')
        send(record_start+' '+record_name);report.update(recording_command_path=record_name,recording_kind=recording_kind);read(.5)
        if recording_kind=='client':
            send('sv_fullupdate');response=read(.6)
            report['client_record_fullupdate_reply']=response;save()
            io.require('Unknown command'not in response,'Owned server full-update command unavailable')
            send('unpause','hideconsole','gameui_hide')
            report['client_record_resume_reply']=read(.5);save()
        index,wire=local['pawn_index'],local['pawn_wire_handle']
        runway=(-1947,-965,-400,0)
        if args.verify_runway:
            report['runway_probes']=[]
            cached=observer.actor_once(index,wire)
            # Test the current map rather than treating command input as proof of motion.
            for candidate in [(-1947,-965,-400,180)]:
                probe=dict(runway=list(candidate),rows=[],refusals=[],settle_frame_refusals=0)
                report['runway_probes'].append(probe)
                send(*runway_commands(candidate));read(.8)
                settle_deadline=time.monotonic()+3
                while time.monotonic()<settle_deadline:
                    try:
                        current=observer.fast_actor(cached)['pawn']['scene_origin']
                    except ValueError as error:
                        if str(error)!='Fast pose/frame changed across paired reads':
                            raise
                        probe['settle_frame_refusals']+=1
                    else:
                        if math.dist(current[:2],candidate[:2])<1:
                            break
                    read(.1)
                else:
                    raise ValueError('Runway setpos was not observed')
                send('+forward')
                probe_started=time.monotonic();deadline=probe_started+8
                try:
                    while time.monotonic()<deadline:
                        try:
                            value=observer.fast_actor(cached)
                            probe['rows'].append(dict(pawn_root=value['pawn']['records'][0][:3],
                                                      scene_origin=value['pawn']['scene_origin'],
                                                      client_tick=value['raw_clock']['tick_candidate'],
                                                      elapsed=time.monotonic()-probe_started))
                            if abs(probe['rows'][-1]['scene_origin'][2]-probe['rows'][0]['scene_origin'][2])>4:
                                probe['left_level_floor']=True;break
                            if len(probe['rows'])>=3 and movement_extent(probe['rows'])>780:break
                        except (ValueError,OSError) as error:probe['refusals'].append(str(error))
                        read(.08)
                finally:send('-forward')
                rows=probe['rows'];segments=[]
                for second in range(5):
                    part=[r for r in rows if second<=r['elapsed']<second+1]
                    segments.append(movement_extent(part) if len(part)>=3 else 0)
                probe['per_second_displacement']=segments
                probe['vertical_span']=max((r['scene_origin'][2] for r in rows),default=0)-min((r['scene_origin'][2] for r in rows),default=0)
                probe['movement_source']='Paired native scene origins; cached bone roots retained separately'
                probe['observed_scene_displacement']=movement_extent(rows)
                # Sparse wall-clock buckets are not evidence of blocked movement.
                # Position commands are acknowledged above; each action is guarded too.
                probe['clear_level_route']=movement_extent(rows)>750 and probe['vertical_span']<2
                save()
                if probe['clear_level_route']:runway=candidate;break
            else:raise ValueError('No clear level runway; movement controls were not collected')
            report['selected_runway']=list(runway)
            send(*runway_commands(runway));read(.8)
        for weapon_index,weapon in enumerate(weapons):
            commands=[] if weapon_index==0 else ['give weapon_'+weapon,controls[weapon]['select_command']]
            if commands:send(*commands);read(2)
            cached=observer.actor_once(index,wire)
            io.require(cached['weapon']['model_name']==controls[weapon]['model'],
                       'Control is not holding requested weapon: '+weapon+'; model='+cached['weapon']['model_name'])
            accepted=0
            for attempt in range(40):
                try:
                    sample=observer.fast_actor(cached)
                    sample['animation']=observer.animation_state(sample)
                    report['samples'].append(dict(control_weapon=weapon,attempt=attempt,local_player=local,**sample));accepted+=1
                except (ValueError,OSError) as error:
                    report['refusals'].append(dict(weapon=weapon,attempt=attempt,error=str(error)))
                save()
                if accepted>=5:break
                read(.05)
            io.require(accepted>=3,'Insufficient stable live control observations: '+weapon)
            read(.3)
            if switch_plan:
                for item in switch_plan['inventory']['weapons']:
                    # The sole T already owns the bomb from round start. An
                    # additional give creates another CC4 and invalidates the
                    # intended single-generation control inventory.
                    if item['weapon'] not in (weapons[0],'knife_t','c4'):send('give weapon_'+item['weapon']);read(.3)
                report['matrix_c4_supply_policy']='Reuse the native T spawn bomb; no duplicate give'
                send('help slot5','help slot3')
                report['matrix_slot_command_help']=read(.2).splitlines()
                if args.action_switch_control or args.return_reload_control:send('-attack','-attack2','-reload','setang -80 0 0')
                send('slot1');read(2)
                for step_index,step in enumerate(switch_plan['rows']):
                    send('echo DRAW_SWITCH_STEP_'+str(step_index),step['command'])
                    began=time.monotonic()
                    completion_witness=None
                    completion_refusals=[]
                    if args.return_reload_control and step['role']=='fire_release':
                        from .readonly_weapon_state_2000943_v1 import weapon_state
                        # Use gameplay-state feedback to schedule the control,
                        # not timing-vector bytes. Prediction later receives
                        # only the independently recorded source events/fields.
                        deadline=time.monotonic()+3;saw_fire=False;text=''
                        while True:
                            current=weapon_state(observer,cached)
                            state=current['values']['m_iWeaponGameplayAnimState']
                            if state==100:saw_fire=True
                            if saw_fire and state==50:
                                completion_witness=current;break
                            io.require(time.monotonic()<deadline,'Missing accepted fire/completion edge for reload control')
                            text+=read(.005)
                        text+=read(step['return_offset'])
                    elif args.draw_switch_control and args.switch_phase=='return'and step['role']=='outgoing':
                        from .readonly_weapon_state_2000943_v1 import weapon_state
                        deadline=time.monotonic()+6;saw_draw=False;text=''
                        while True:
                            try:
                                current_actor=observer.actor_once(index,wire)
                                if current_actor['weapon']['model_name']==step['model']:
                                    current=weapon_state(observer,current_actor)
                                    state=current['values']['m_iWeaponGameplayAnimState']
                                    if state==11:saw_draw=True
                                    if saw_draw and state==50:
                                        completion_witness=current;break
                            except ValueError as error:
                                if str(error)!='Native weapon state changed across paired reads':raise
                                completion_refusals.append(str(error))
                            io.require(time.monotonic()<deadline,'Missing source-control draw completion for return switch')
                            text+=read(.005)
                        text+=read(step['seconds'])
                    else:text=read(step['seconds'])
                    if args.return_reload_control and step['role']=='fire_press':send('-attack')
                    io.require('Unknown command' not in text and 'Unable to process input keybinding'not in text,
                               'Draw-switch selection or view input command unavailable')
                    point=dict(step,elapsed_seconds=time.monotonic()-began)
                    if completion_witness:
                        key='control_only_fire_completion_witness'if args.return_reload_control else'control_only_draw_completion_witness'
                        point[key]=completion_witness
                        if completion_refusals:point['control_only_completion_read_refusals']=completion_refusals
                    if step['role']in('anchor','incoming','settled') or args.stationary_c4_ak_grip_control:
                        observed=observer.actor_once(index,wire)
                        point.update(actual_weapon_model=observed['weapon']['model_name'],
                            actual_weapon_handle=observed['active_weapon_wire_handle'])
                        if observed['weapon']['model_name']!=step['model']:
                            report['draw_switch_selection_failure']=dict(point)
                        io.require(observed['weapon']['model_name']==step['model'],
                            'Draw-switch control selected another weapon: '+step['weapon']+'; actual='+observed['weapon']['model_name'])
                    report['draw_switch_steps'].append(point);save()
            if args.motion and weapon in motion_weapons:
                actions=(scope_actions(args.scope_cycles,args.scope_early_draw) if args.scope_control else c4_actions(args.c4_site) if args.c4_control else grenade_actions(weapon) if args.grenade_control else
                    motion_actions(args.stance_transitions,runway,args.fire_settle_seconds,
                        args.single_shots,controls[weapon]['gear_slot']=='melee',args.secondary_shots,args.knife_idle_seconds))
                if args.knife_deploy_control:
                    actions=motion_actions()[:6]
                for name,commands,stop,duration in actions:
                    if args.consume_grenades and name.endswith('_supply'):
                        duration=max(duration,.8)
                    if args.consume_grenades and name=='strong_supply':
                        # The requested grenade was supplied during setup.
                        # Giving another here leaves a spare in the inventory
                        # and prevents the held generation's final deletion.
                        commands=[]
                    contact_setup=[]
                    if args.knife_world_control and name.startswith(('single_fire_','secondary_fire_')):
                        setup=runway_commands(runway)+['+duck','setang 89 0 0']
                        send(*setup);text=read(.6)
                        io.require('Unknown command' not in text,'Unknown knife world setup command')
                    if args.knife_contact_control and name.startswith(('single_fire_','secondary_fire_')):
                        # Ordinary owned-server commands only. Fresh targets
                        # avoid carrying health/death state between strikes.
                        contact_setup=[runway_commands(runway)+['bot_kick','mp_join_grace_time 9999',
                            'mp_respawn_on_death_t 1','bot_stop 1','bot_dont_shoot 1','bot_add_t'],
                            ['setang 65 0 0'],['bot_place'],['setang 0 0 0']]
                        for setup in contact_setup:
                            send(*setup);text=read(1 if 'bot_add_t' in setup else .3)
                            io.require('Unknown command' not in text,'Unknown knife contact setup command')
                        deadline=time.monotonic()+2;setup_refusals=[]
                        repositioned=False
                        while True:
                            try:
                                targets=contact_targets(observer,local)
                                io.require(len(targets)==1,'One live contact target required')
                                if args.knife_contact_facing=='front' and not repositioned:
                                    x,y,z=targets[0]['scene_origin']
                                    setup=[f'setpos {x+36:g} {y:g} {z+16:g}','setang 0 180 0']
                                    send(*setup);read(.4);contact_setup.append(setup);repositioned=True
                                own=observer.fast_actor(cached)['pawn']['scene_origin']
                                io.require(math.dist(own[:2],targets[0]['scene_origin'][:2])<45
                                    and abs(own[2]-targets[0]['scene_origin'][2])<20,'Contact target is out of reach')
                                break
                            except (ValueError,OSError) as error:
                                setup_refusals.append(str(error))
                                io.require(time.monotonic()<deadline,'Contact setup did not stabilize: '+str(error))
                                read(.04)
                        duration=1.8
                    window=dict(weapon=weapon,action=name,commands=commands,stop_commands=stop,seconds=duration,rows=[],refusals={})
                    if args.knife_world_control:window['world_control_requested']=True
                    if contact_setup:
                        window.update(contact_setup_commands=contact_setup,contact_targets_before=targets,
                            contact_setup_refusals=setup_refusals)
                    report['motion_windows'].append(window);previous=None;refused=collections.Counter()
                    send('echo MP9_NATIVE_CONTROL_'+name,*commands);started=time.monotonic();deadline=started+duration
                    release_at=started+.05 if (args.normal_reload and name=='reload'
                        or name.startswith(('single_fire_','secondary_fire_','scope_enter_','scoped_fire_'))) else None
                    if args.scope_control and name.startswith(('scope_enter_','scoped_fire_')):release_at=started+.25
                    try:
                        while time.monotonic()<deadline:
                            if release_at is not None and time.monotonic()>=release_at:
                                send(*stop)
                                window['release_after_seconds']=time.monotonic()-started
                                release_at=None
                            try:
                                if cached is None:cached=observer.actor_once(index,wire)
                                value=observer.fast_actor(cached)
                                row=compact_pose(value,previous)
                                row.update(client_frame=value['raw_clock']['frame_candidate'],
                                           scene_origin=value['pawn']['scene_origin'],
                                           client_tick=value['raw_clock']['tick_candidate'])
                                window['rows'].append(row);previous=value
                            except (ValueError,OSError) as error:
                                refused[str(error)]+=1
                                if (args.grenade_control or args.c4_control or args.scope_early_draw) and 'frame changed across paired reads' not in str(error):cached=None
                            text=read(.04)
                            io.require('Unknown command' not in text,'Unknown genuine control input: '+name)
                    finally:
                        send(*stop)
                    window['refusals']=dict(refused);save();read(.3)
                    io.require(len(window['rows'])>=3,'Insufficient genuine action observations: '+name)
                    if name.startswith('run_before_crouch_'):
                        roots=[r['pawn_root'] for r in window['rows']]
                        distance=max(math.dist(roots[0],p) for p in roots)
                        window['observed_root_extent']=distance
                        io.require(distance>50,'Running transition control was obstructed')
                    if name.startswith(('crouch_enter_','crouch_hold_','crouch_exit_')):
                        window['observed_root_displacement']=movement_extent(window['rows'])
                        io.require(window['observed_root_displacement']>30,'Moving stance control was obstructed: '+name)
                positions=[row['pawn_root'] for window in report['motion_windows'] for row in window['rows']
                           if window['action'] in ('forward','backward','left','right','crouch_forward')]
                report['motion_root_extent']=max(math.dist(positions[0],position) for position in positions)
                io.require(report['motion_root_extent']>10,'Movement inputs did not produce a useful genuine control')
            for redraw_kind,repeat in ([('standing',i) for i in range(args.redraws)]+
                                        [('crouched_moving',i) for i in range(args.crouched_redraws)]+
                                        [('running',i) for i in range(args.running_redraws)]+
                                        [('walking',i) for i in range(args.walking_redraws)]):
                if redraw_kind in ('crouched_moving','running','walking'):
                    send(*runway_commands(runway));read(.6)
                    if redraw_kind=='crouched_moving':send('+duck')
                    if redraw_kind=='walking':send('+sprint')
                    approach=(.25,.5,.75,1.,1.25)[repeat%5] if args.vary_draw_phase else 1.
                    send('+forward');read(approach)
                if args.redraw_after_shot:
                    send('+attack');read(.04);send('-attack')
                fallback='slot2' if controls[weapon]['gear_slot']=='melee' else 'slot3'
                send(fallback);read(.05 if args.redraw_after_shot else .5)
                send(controls[weapon]['select_command'])
                redraw_seconds=(2.2+args.knife_idle_seconds if args.knife_deploy_control
                    and redraw_kind=='standing' and repeat==args.redraws-1 else 2.2)
                window=dict(weapon=weapon,action='redraw',repeat=repeat,after_shot=args.redraw_after_shot,
                            redraw_kind=redraw_kind,
                            approach_seconds=approach if redraw_kind in ('crouched_moving','running','walking') else None,
                            view_turn_degrees=args.draw_view_turn,
                            commands=[fallback,controls[weapon]['select_command']],seconds=redraw_seconds,rows=[],refusals={})
                report['motion_windows'].append(window)
                cached=None;previous=None;refused=collections.Counter();deadline=time.monotonic()+redraw_seconds;turned=False
                while time.monotonic()<deadline:
                    if args.draw_view_turn and not turned and redraw_seconds-(deadline-time.monotonic())>=.4:
                        send(f'setang 0 {runway[3]+args.draw_view_turn:g} 0');turned=True
                        window['view_turn_command_sent']=True
                    try:
                        if cached is None:cached=observer.actor_once(index,wire)
                        value=observer.fast_actor(cached)
                        io.require(value['weapon']['model_name']==controls[weapon]['model'],'Requested weapon redraw is not yet observed')
                        row=compact_pose(value,previous)
                        row.update(client_frame=value['raw_clock']['frame_candidate'],client_tick=value['raw_clock']['tick_candidate'],
                                   scene_origin=value['pawn']['scene_origin'])
                        window['rows'].append(row);previous=value
                    except (ValueError,OSError) as error:
                        refused[str(error)]+=1;cached=None
                    text=read(.04)
                    io.require('Unknown command' not in text,'Unknown genuine redraw input')
                window['refusals']=dict(refused);save();read(.3)
                io.require(len(window['rows'])>=3,'Insufficient genuine redraw observations')
                if redraw_kind in ('crouched_moving','running','walking'):
                    window['observed_root_displacement']=movement_extent(window['rows'])
                    io.require(window['observed_root_displacement']>60,'Moving redraw control was obstructed')
                if redraw_kind in ('crouched_moving','running','walking'):send('-forward','-duck','-sprint');read(.3)
        if args.aim_lifecycle_control:
            lifecycle_runner(observer,send,read,report,save)
            io.require(io.pin(report['aim_lifecycle_source']['path'])==report['aim_lifecycle_source'],
                       'Aim lifecycle helper changed during recording')
        if control_runner is not None:
            control_runner(observer,send,read,report,save)
            io.require(io.pin(report['custom_control_source']['path'])==report['custom_control_source'],
                       'Custom genuine control changed during recording')
        send(record_stop);read(.5);report['state']='observations_collected'
    except Exception as error:
        report['state']='failed';report['error']=str(error)
    finally:
        if observer:report['process_memory_reads']=observer.read_count;observer.close()
        if process and process.poll() is None:
            try:
                if connection:send('-attack','-attack2','-reload','-forward','-back','-left','-right','-duck','-sprint',record_stop)
                from .owned_netcon_shutdown_2000943_v1 import quit_and_wait
                report['owned_shutdown']={}
                quit_and_wait(process,connection,send,log,report['owned_shutdown'])
            except Exception as error:
                report['state']='failed';report['shutdown_error']=str(error)
                process.terminate();process.wait(timeout=20)
        if connection:connection.close()
        log.close()
        recorded=record_path.with_suffix('.dem')
        if staged_record.exists() and staged_record.stat().st_size:
            staged_ref=io.pin(staged_record)
            io.require(not recorded.exists(),'Fresh retained control recording required')
            shutil.copyfile(staged_record,recorded)
            io.require(io.pin(recorded)['sha256']==staged_ref['sha256'],'Control recording copy differs')
            subprocess.run(['powershell.exe','-NoProfile','-Command',
                            'Remove-Item -LiteralPath $env:CONTROL_OWNED_RECORD -ErrorAction Stop'],
                           env={**os.environ,'CONTROL_OWNED_RECORD':str(staged_record)},check=True,capture_output=True)
            report['owned_record_retired']=not staged_record.exists()
        report.update(owned_process_closed=not process or process.poll() is not None,
                      process_exit_code=process.returncode if process else None,elapsed_seconds=round(time.monotonic()-run_started,2),
                      runtime_unchanged=io.pin(exe)==exe_ref,recorded_demo=io.pin(recorded) if recorded.exists() else None)
        refs=[report['reader'],report['shutdown_source']]+([report['adapter_source']]if report['adapter_source']else[])
        if report['custom_control_source']is not None:refs.append(report['custom_control_source'])
        if report['custom_prepare_source']is not None:refs.append(report['custom_prepare_source'])
        report['sources_unchanged']=all(io.pin(r['path'])==r for r in refs)
        if report['state']=='observations_collected'and report['recorded_demo']is None:
            report['state']='failed';report['error']='Owned requested recording was not produced'
        if not report['sources_unchanged']or process is not None and process.returncode!=0:
            report['state']='failed';report['closure_error']='Reader/adapter/shutdown changed or native exit was not0'
        save()
    if args.grenade_control and report.get('recorded_demo'):
        from ..external_cs2_upgrader_v1 import source_weapon_events
        events=source_weapon_events.read_events(Path(report['recorded_demo']['path']))
        damaged=[e for e in events if e['name']=='player_death' or e['name']=='player_hurt'
            and (e['keys']['dmg_health']or e['keys']['dmg_armor'])]
        report['grenade_damage_audit']=dict(damage_or_death_events=len(damaged),undamaged=not damaged,
            source=report['recorded_demo'],console_settings_are_not_a_damage_witness=True)
        if damaged and report['state']=='observations_collected':
            report.update(state='failed',error='Recorded grenade control has damage or death events')
        save()
    print(json.dumps({k:report.get(k) for k in ('state','error','owned_process_closed','process_exit_code','recorded_demo')}))
    return 0 if report['state']=='observations_collected' else 1


if __name__=='__main__':raise SystemExit(main())

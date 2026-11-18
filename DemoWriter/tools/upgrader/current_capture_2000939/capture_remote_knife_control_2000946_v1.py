"""Test a one-slot owned dedicated server and network client POV recording.

Only ordinary console controls and paired read-only pose observations are used.
A recorded file is not a qualified playback/calibration or converted demo.
"""
import argparse
import collections
import json
from pathlib import Path
import select
import shutil
import socket
import subprocess
import time
import uuid

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..read_netcon_tcp_rows_winapi_v1 import read_netcon_tcp_rows
from ..readonly_pose_metrics_v1 import compact_pose
from .probe_dedicated_server_2000946_v1 import PINS,memory_snapshot
from .owned_netcon_shutdown_2000943_v1 import quit_and_wait
from .readonly_pose_2000946_v1 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply as apply_fps,restore as restore_fps

MODEL='agents/models/tm_balkan/tm_balkan_variantg.vmdl'
ORDER='B3D7046B278C307F6B36A87B48EC9B61412891D9EB561C8CB767912DBEC359E2'
CLIENT_SHA='39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D'


def process_ids():
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',
        '@(Get-Process cs2 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id) | ConvertTo-Json -Compress'],
        capture_output=True,text=True,timeout=10,check=True)
    value=json.loads(result.stdout or '[]')
    return set(value if isinstance(value,list)else[value])


def active_console_rows(port):
    # Closed connections can remain in TIME_WAIT after both owned processes
    # exited. They have no owner and do not constitute an active console.
    return [row for row in read_netcon_tcp_rows(port)if row['State']!='TimeWait']


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv);out=fresh_directory(args.out);out.mkdir()
    refs=[io.pin(io.GAME/name)for name in PINS]
    io.require(all(ref['sha256']==sha for ref,sha in zip(refs,PINS.values())),'Exact server runtime required')
    client_ref=io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client_ref['sha256']==CLIENT_SHA,'Exact current client required')
    io.require(not process_ids()and not active_console_rows(31397)and not active_console_rows(31398),
        'Another CS2 session owns the lane')
    udp=subprocess.run(['powershell.exe','-NoProfile','-Command',
        'if(Get-NetUDPEndpoint -LocalPort 27021 -ErrorAction SilentlyContinue){exit 1}'],capture_output=True)
    io.require(udp.returncode==0,'Dedicated UDP port is occupied')
    record='codex_remote_knife_'+uuid.uuid4().hex
    staged=io.GAME/'csgo'/(record+'.dem');io.require(not staged.exists(),'Fresh owned recording required')
    report=dict(schema='remote-knife-recording-control.2000946.v1',producer=io.pin(__file__),
        runtime=refs+[client_ref],state='preparing',frames_saved=0,dll_injection=False,
        process_memory_writes=0,external_native_calls=0,windows=[],sessions=[],
        playback_qualified=False,calibration_qualified=False,conversion_qualified=False)
    sessions=[];observer=None;client=None;fps_controls=[]
    report['fps_controls']=fps_controls
    def save():
        (out/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    def send(session,*commands):
        for command in commands:
            session['log'].write('SENT: '+command+'\n');session['log'].flush()
            session['socket'].sendall((command+'\n').encode())
    def pump(seconds):
        end=time.monotonic()+seconds;text={}
        while time.monotonic()<end:
            for session in sessions:
                io.require(session['process'].poll()is None,'Owned '+session['name']+' exited')
            channels={s['socket']:s for s in sessions if s.get('socket')is not None}
            if not channels:time.sleep(min(.05,max(0,end-time.monotonic())));continue
            ready,_,_=select.select(list(channels),[],[],min(.1,max(0,end-time.monotonic())))
            for channel in ready:
                data=channel.recv(65536);io.require(data,'Owned console closed')
                session=channels[channel];value=data.decode('utf8','replace')
                session['log'].write(value);session['log'].flush()
                text[session['name']]=text.get(session['name'],'')+value
                io.require(len(text[session['name']])<2*1024**2 and 'FATAL ERROR'not in value,
                    'Bounded nonfatal console output required')
        return text
    def launch(name,port,options,expected_existing):
        io.require(process_ids()==expected_existing,'CS2 custody changed before launch')
        startup=subprocess.STARTUPINFO();startup.dwFlags=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
        exe=io.GAME/'bin/win64/cs2.exe'
        command=[str(exe),'-insecure','-novid','-nojoy','-nosound','-console','-netconport',str(port)]+options
        session=dict(name=name,log=(out/(name+'.netcon.private.log')).open('w',encoding='utf8'),socket=None)
        with(out/(name+'.process.private.log')).open('wb')as output:
            session['process']=subprocess.Popen(command,cwd=exe.parent,stdout=output,stderr=subprocess.STDOUT,
                startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW if name=='server'else 0)
        sessions.append(session)
        receipt=dict(name=name,pid=session['process'].pid,launch=command);session['receipt']=receipt
        report['sessions'].append(receipt);save();deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            try:session['socket']=socket.create_connection(('127.0.0.1',port),timeout=.2);break
            except OSError:pump(.2)
        io.require(session['socket']is not None,'Owned NetCon unavailable')
        listeners=[r for r in read_netcon_tcp_rows(port)if r['State']=='Listen']
        io.require(listeners and {r['OwningProcess']for r in listeners}=={session['process'].pid},
            'Owned NetCon process mismatch')
        marker='REMOTE_READY_'+uuid.uuid4().hex;send(session,'echo '+marker)
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            if marker in pump(.5).get(name,''):return session
        raise ValueError('Owned console readiness not observed')
    def actor_until(predicate,seconds):
        deadline=time.monotonic()+seconds;refusals=collections.Counter();last=None;cached=None
        while time.monotonic()<deadline:
            pump(.15)
            try:
                local=observer.local_player()
                if cached is None:cached=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                last=observer.fast_actor(cached)
                if predicate(last):return last
            except(ValueError,OSError)as error:refusals[str(error)]+=1;cached=None
        report['actor_wait_refusals']=dict(refusals)
        if last is not None:report['last_actor_model']=last['pawn']['model_name']
        save();raise ValueError('Required paired native actor state was not observed')
    try:
        server=launch('server',31398,['-dedicated','-maxplayers','1','-ip','127.0.0.1',
            '-port','27021','+sv_lan','1','+tv_enable','0','+sv_cheats','1','+map','de_nuke'],set())
        text='';deadline=time.monotonic()+100
        while time.monotonic()<deadline:
            send(server,'status');text+=pump(.5).get('server','')
            if 'ss_loading -> ss_active'in text:break
            io.require(len(text)<2*1024**2,'Bounded server readiness evidence required')
        else:raise ValueError('Dedicated server did not reach active map state')
        report['server_active_reply']=text[-12000:]
        report['server_memory']=memory_snapshot(server['process'].pid);save()
        io.require(report['server_memory']['commit_available']>8*1024**3 and
            report['server_memory']['physical_available']>4*1024**3,'Insufficient measured client headroom')
        send(server,'sv_cheats 1','mp_autoteambalance 0','mp_limitteams 0','mp_freezetime 0',
            'mp_ignore_round_win_conditions 1','mp_warmup_end','bot_kick');pump(.5)
        client=launch('client',31397,['-windowed','-w','1136','-h','640'],{server['process'].pid})
        apply_fps(lambda *cmd:send(client,*cmd),lambda seconds:pump(seconds).get('client',''),120,fps_controls)
        send(client,'connect 127.0.0.1:27021');pump(4)
        send(client,'jointeam 2');pump(2);send(server,'mp_restartgame 1');pump(3)
        observer=OwnedReader(client['process']);report['connected_actor']=compact_pose(actor_until(lambda a:a['health']>0,15))
        send(client,'ent_create prop_dynamic { "model" "'+MODEL+'" "targetname" "codex_remote_precache" }');pump(1)
        send(client,'setmodel ../agents/models/tm_balkan/tm_balkan_variantg');pump(.5)
        actor=actor_until(lambda a:a['pawn']['model_name']==MODEL,6)
        io.require(actor['pawn']['bone_order_sha256']==ORDER,'Matched physical bone order required')
        report['prepared_actor']=compact_pose(actor);save()
        send(client,'ent_fire codex_remote_precache Kill','record '+record);report['recording_command']=record;save();pump(2)
        actor_until(lambda a:a['pawn']['model_name']==MODEL,3)
        send(client,'give weapon_ak47');pump(.5);send(client,'give weapon_knife_t');pump(.5)
        send(client,'-forward','setpos -1947 -965 -400','setang 3 180 0');pump(.7)
        send(client,'give weapon_glock');pump(.5);send(client,'slot2');pump(.8)
        actor_until(lambda a:a['weapon']['model_name']=='weapons/models/glock18/weapon_pist_glock18.vmdl',4)
        send(client,'+forward');pump(.7);send(client,'slot3')
        window=dict(rows=[],refusals={});report['windows'].append(window);deadline=time.monotonic()+2;previous=None;cached=None
        while time.monotonic()<deadline:
            pump(.02)
            try:
                local=observer.local_player()
                if cached is None:cached=observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
                actor=observer.fast_actor(cached)
                row=compact_pose(actor,previous);row['scene_origin']=actor['pawn']['scene_origin']
                row['client_tick_candidate']=actor['raw_clock']['tick_candidate']
                window['rows'].append(row);previous=actor
            except(ValueError,OSError)as error:
                window['refusals'][str(error)]=window['refusals'].get(str(error),0)+1;cached=None
        send(client,'-forward','stop');pump(1)
        io.require(len(window['rows'])>=20,'Insufficient remote paired pose observations')
        io.require(staged.is_file()and staged.stat().st_size>1024,'Remote client did not produce requested recording')
        report['state']='recording_observed';save()
    except Exception as error:report.update(state='failed',error=str(error));save()
    finally:
        if observer is not None:observer.close()
        if client is not None and client['process'].poll()is None and client['socket']is not None:
            try:
                send(client,'-forward','-duck','-sprint','stop','ent_fire codex_remote_precache Kill');pump(.2)
                restore_fps(lambda *cmd:send(client,*cmd),lambda seconds:pump(seconds).get('client',''),fps_controls)
                report['controls_restored']=all(c['restored']for c in fps_controls)
            except Exception as error:report.update(state='failed',restore_error=str(error))
        for session in reversed(sessions):
            shutdown={};session['receipt']['shutdown']=shutdown
            try:quit_and_wait(session['process'],session['socket'],lambda *cmd,s=session:send(s,*cmd),session['log'],shutdown)
            except Exception as error:report.update(state='failed',shutdown_error=str(error))
            session['receipt'].update(closed=session['process'].poll()is not None,exit_code=session['process'].returncode)
            if session['socket']is not None:session['socket'].close()
            session['log'].close()
        report['all_owned_closed']=all(s['receipt']['closed']and s['receipt']['exit_code']==0 for s in sessions)
        report['runtime_unchanged']=all(io.pin(r['path'])==r for r in refs+[client_ref])
        if staged.is_file()and report['all_owned_closed']:
            io.ordinary_path(staged,(io.GAME,));original=io.pin(staged);target=out/'source-control.dem'
            with staged.open('rb')as source,target.open('xb')as dest:shutil.copyfileobj(source,dest)
            copied=io.pin(target);io.require((copied['bytes'],copied['sha256'])==(original['bytes'],original['sha256']),
                'Recorded copy differs')
            report.update(recording=copied,staged_recording=original)
            io.require(not process_ids(),'Preserve staged recording while a CS2 process remains')
            subprocess.run(['powershell.exe','-NoProfile','-Command',
                "Remove-Item -LiteralPath '"+str(staged).replace("'","''")+"' -ErrorAction Stop"],check=True,capture_output=True)
            report['staged_recording_retired']=not staged.exists()
        if not report['all_owned_closed']or not report['runtime_unchanged']:report['state']='failed'
        save()
    print(json.dumps({k:report.get(k)for k in ('state','error','recording','all_owned_closed')}))
    return 0 if report['state']=='recording_observed'else 1


if __name__=='__main__':raise SystemExit(main())

"""Restore two owned capture settings and check stock Nuke after a device reset.

No DLL, process writes, frames or demo acceptance. The exact failed receipt
supplies the original settings. A new graphics-driver event is a failure.
"""
import argparse
import json
from pathlib import Path
import re
import socket
import subprocess
import time
import uuid

from .current_capture_2000938 import destination_dockcase_v1 as io
from .read_netcon_tcp_rows_winapi_v1 import read_netcon_tcp_rows
from .current_capture_2000939.readonly_pose_2000947_v1 import CLIENT_SHA
from .current_capture_2000939.owned_netcon_shutdown_2000943_v1 import quit_and_wait

PORT=31397


def graphics_events():
    command="$e=@(Get-WinEvent -FilterHashtable @{LogName='System';StartTime=(Get-Date).AddDays(-1)} -ErrorAction SilentlyContinue | Where-Object { $_.ProviderName -in @('Display','nvlddmkm') } | Select-Object -First 8 @{n='utc';e={$_.TimeCreated.ToUniversalTime().ToString('o')}},Id,RecordId,ProviderName); ConvertTo-Json -InputObject $e -Compress"
    raw=subprocess.check_output(['powershell.exe','-NoProfile','-Command',command],timeout=20)
    result=json.loads(raw);io.require(type(result)is list,'Bounded graphics event census required');return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--failed',type=Path,required=True);parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    fr,failed=io.document(args.failed);controls=failed['owned_fps_limit_controls'];prediction=failed['demo_prediction_control']
    io.require(failed['state']=='failed'and failed['owned_process_closed']and failed['process_exit_code']!=0
               and len(controls)==1 and controls[0]['name']=='fps_max'and controls[0]['original']==120
               and prediction['name']=='cl_demo_predict'and prediction['original']==1 and failed['frames_saved']==0,
               'Exact closed owned failed capture and original controls required')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh physical Dockcase diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    process_rows=subprocess.check_output(['powershell.exe','-NoProfile','-Command',"@(Get-Process -Name cs2,view,qrenderdoc,renderdoccmd -ErrorAction SilentlyContinue).Count"],timeout=15)
    io.require(int(process_rows.strip())==0 and not any(r['State']=='Listen'for r in read_netcon_tcp_rows(PORT)),'Shared GPU/CS2 lane must be clear')
    client=io.pin(io.GAME/'csgo/bin/win64/client.dll');exe=io.pin(io.GAME/'bin/win64/cs2.exe')
    io.require(client['sha256']==CLIENT_SHA and exe['sha256']=='3020E5EE5D625BEBB971E7A853ACF9BC3C70F77ADE540FFC2A04EE2669280BA2','Exact installed2000947 required')
    args.out.mkdir();report=dict(schema='owned-graphics-recovery.2000947.v1',producer=io.pin(__file__),failed=fr,client=client,exe=exe,
        state='starting',graphics_before=graphics_events(),frames_saved=0,dll_injection=False,process_memory_writes=0,engine_function_calls=0,
        originals=dict(fps_max=120,cl_demo_predict=1),controls_restored=False,conversion_qualified=False,promoted=False)
    rp=args.out/'result.json'
    def save():rp.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8',newline='')
    process=None;connection=None;save()
    with(args.out/'netcon.private.log').open('x',encoding='utf8')as log,(args.out/'process.private.log').open('x',encoding='utf8')as output:
        def send(*commands):
            for command in commands:connection.sendall((command+'\n').encode('ascii'));log.write('SENT: '+command+'\n');log.flush()
        def read(seconds):
            deadline=time.monotonic()+seconds;chunks=[]
            while time.monotonic()<deadline:
                connection.settimeout(min(.1,max(.001,deadline-time.monotonic())))
                try:data=connection.recv(262144)
                except socket.timeout:continue
                io.require(bool(data),'Owned console closed unexpectedly')
                text=data.decode('utf8','replace');chunks.append(text);log.write(text);log.flush()
                io.require('DXGI_ERROR_DEVICE'not in text and 'FATAL ERROR'not in text,'Native graphics or fatal failure')
            return ''.join(chunks)
        try:
            startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
            launch=[exe['path'],'-insecure','-novid','-nojoy','-nosound','-windowed','-w','1136','-h','640','-console','-netconport',str(PORT)]
            process=subprocess.Popen(launch,cwd=io.GAME/'bin/win64',stdout=output,stderr=subprocess.STDOUT,startupinfo=startup)
            report.update(pid=process.pid,launch=launch);save();deadline=time.monotonic()+90
            while time.monotonic()<deadline:
                io.require(process.poll()is None,'Owned recovery process exited at startup')
                try:connection=socket.create_connection(('127.0.0.1',PORT),timeout=.5);break
                except OSError:time.sleep(.25)
            io.require(connection is not None,'Owned recovery console unavailable')
            listeners=[r for r in read_netcon_tcp_rows(PORT)if r['State']=='Listen']
            io.require(len(listeners)==1 and listeners[0]['OwningProcess']==process.pid,'Wrong console owner')
            token='RECOVERY_'+uuid.uuid4().hex;send('fps_max 30','cl_demo_predict 1','echo '+token);text='';deadline=time.monotonic()+60
            while token not in text and time.monotonic()<deadline:text+=read(.5)
            io.require(token in text,'Owned menu readiness not witnessed')
            send('map de_nuke');text='';deadline=time.monotonic()+120
            while 'Created physics for de_nuke'not in text and time.monotonic()<deadline:text+=read(.5)
            io.require('Created physics for de_nuke'in text,'Stock map initialization not witnessed');report['stock_nuke_physics_observed']=True;save()
            for _ in range(12):read(.5);io.require(process.poll()is None,'Recovery process exited during map observation')
            send('fps_max 120','cl_demo_predict 1','fps_max','cl_demo_predict');text=read(1)
            io.require(re.search(r'fps_max\s*=\s*120(?:\.0+)?\b',text)and re.search(r'cl_demo_predict\s*=\s*1\b',text),'Original controls not independently read back')
            report.update(controls_restored=True,control_readback=text,state='stock_map_observed')
        except BaseException as error:report.update(state='failed',error=str(error));raise
        finally:
            if process is not None:
                shutdown={};report['owned_shutdown']=shutdown
                try:quit_and_wait(process,connection,send,log,shutdown,timeout=25)
                except BaseException as error:
                    report.update(state='failed',shutdown_error=str(error))
                    if process.poll()is None:process.terminate();process.wait(timeout=10);shutdown['forced_termination']=True
                report.update(owned_process_closed=process.poll()is not None,process_exit_code=process.returncode)
            if connection is not None:connection.close()
            report['graphics_after']=graphics_events()
            previous=max((e['RecordId']for e in report['graphics_before']),default=0)
            report['new_graphics_events']=[e for e in report['graphics_after']if e['RecordId']>previous]
            report['runtime_unchanged']=io.pin(client['path'])==client and io.pin(exe['path'])==exe
            if report['state']=='stock_map_observed'and report['controls_restored']and report.get('process_exit_code')==0 and not report['new_graphics_events']and report['runtime_unchanged']:report['state']='closed_stock_map_recovery_checked'
            else:report['state']='failed'
            save()
    io.require(report['state']=='closed_stock_map_recovery_checked','Recovery diagnostic failed; preserve evidence and do not retry a capture automatically')
    print(json.dumps(dict(report=io.pin(rp),state=report['state'],controls_restored=True)))


if __name__=='__main__':main()

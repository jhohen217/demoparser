"""Probe and normally close an owned one-slot headless current server.

No renderer, recording, injected module, process-memory access or engine call
is used. A startup pass is not native pose or demo-conversion qualification.
"""
import argparse
import ctypes
import json
from pathlib import Path
import socket
import subprocess
import time
import uuid

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..read_netcon_tcp_rows_winapi_v1 import read_netcon_tcp_rows
from .owned_netcon_shutdown_2000943_v1 import quit_and_wait

PORT = 31398
UDP_PORT = 27021
PINS = {
    'bin/win64/cs2.exe': '3020E5EE5D625BEBB971E7A853ACF9BC3C70F77ADE540FFC2A04EE2669280BA2',
    'bin/win64/engine2.dll': '604E3D5420023826991C7C0AC575229B39E505912F7AE0D5EA5B82900970F79E',
    'csgo/bin/win64/server.dll': '49BE21E8C22A1EBC7DA09BAA77568CF69D229EAE0C434C1AEF5E405910D6FDDD',
    'csgo/steam.inf': '9625C72EF5C9643A6846D47A1AFB2FCAF05A681F4732EE2F8E620C6AD3D29B60',
}


def memory_snapshot(pid=None):
    """Read public OS memory counters, without reading process address space."""
    class Memory(ctypes.Structure):
        _fields_ = [('length',ctypes.c_uint32),('load',ctypes.c_uint32)]+[
            (name,ctypes.c_uint64)for name in ('physical_total','physical_available',
            'commit_limit','commit_available','virtual_total','virtual_available','extended_available')]
    value=Memory();value.length=ctypes.sizeof(value)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes=[ctypes.POINTER(Memory)]
    kernel.GlobalMemoryStatusEx.restype=ctypes.c_int
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(value)):
        raise ctypes.WinError(ctypes.get_last_error())
    result={name:int(getattr(value,name))for name in ('physical_total','physical_available',
        'commit_limit','commit_available')}
    if pid is not None:
        io.require(type(pid)is int and pid>0,'Owned PID required')
        query=subprocess.run(['powershell.exe','-NoProfile','-Command',
            f'Get-Process -Id {pid} -ErrorAction Stop | Select-Object Id,WorkingSet64,PrivateMemorySize64 | ConvertTo-Json -Compress'],
            capture_output=True,text=True,timeout=10,check=True)
        result['owned_process']=json.loads(query.stdout)
        io.require(result['owned_process']['Id']==pid,'Memory observation owner differs')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args(argv)
    out = fresh_directory(args.out);out.mkdir()
    refs = [io.pin(io.GAME/name) for name in PINS]
    io.require(all(ref['sha256']==digest for ref,digest in zip(refs,PINS.values())),
               'Reviewed current dedicated runtime required')
    quiet = subprocess.run(['powershell.exe','-NoProfile','-Command',
        'if(Get-Process cs2 -ErrorAction SilentlyContinue){exit 1}'],capture_output=True)
    io.require(quiet.returncode==0 and not read_netcon_tcp_rows(PORT),'Dedicated probe needs a free owned slot')
    udp=subprocess.run(['powershell.exe','-NoProfile','-Command',
        f'if(Get-NetUDPEndpoint -LocalPort {UDP_PORT} -ErrorAction SilentlyContinue){{exit 1}}'],capture_output=True)
    io.require(udp.returncode==0,'Dedicated UDP port is occupied')
    exe = io.GAME/'bin/win64/cs2.exe'
    launch = [str(exe),'-dedicated','-insecure','-novid','-nojoy','-nosound','-console',
        '-maxplayers','1','-ip','127.0.0.1','-port',str(UDP_PORT),'-netconport',str(PORT),
        '+sv_lan','1','+tv_enable','0','+sv_cheats','1','+map','de_nuke']
    result = dict(schema='owned-dedicated-startup-probe.2000946.v1',producer=io.pin(__file__),
        runtime=refs,launch=launch,state='preparing',frames_saved=0,dll_injection=False,
        process_memory_reads=0,process_memory_writes=0,external_native_calls=0,
        pose_qualified=False,recording_qualified=False,conversion_qualified=False,
        memory_before=memory_snapshot())
    process = None;connection = None
    log = (out/'netcon.private.log').open('w',encoding='utf8')
    started = time.monotonic()
    def save():
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    def send(*commands):
        for command in commands:
            log.write('SENT: '+command+'\n');log.flush()
            connection.sendall((command+'\n').encode())
    def read(seconds):
        end=time.monotonic()+seconds;text=''
        while time.monotonic()<end:
            io.require(process.poll()is None,'Owned dedicated server exited')
            connection.settimeout(min(.2,max(.001,end-time.monotonic())))
            try:data=connection.recv(65536)
            except socket.timeout:continue
            io.require(data,'Owned server NetCon closed')
            value=data.decode('utf8','replace');log.write(value);log.flush();text+=value
            io.require(len(text)<=1024**2 and 'FATAL ERROR'not in text,'Bounded nonfatal server response required')
        return text
    try:
        startup=subprocess.STARTUPINFO();startup.dwFlags=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
        with (out/'process.private.log').open('wb')as output:
            process=subprocess.Popen(launch,cwd=exe.parent,stdout=output,stderr=subprocess.STDOUT,
                startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW)
        result.update(pid=process.pid,state='starting');save()
        deadline=time.monotonic()+100
        while time.monotonic()<deadline:
            io.require(process.poll()is None,'Dedicated server exited before NetCon')
            try:connection=socket.create_connection(('127.0.0.1',PORT),timeout=1);break
            except OSError:time.sleep(.25)
        io.require(connection is not None,'Dedicated NetCon unavailable')
        listeners=[r for r in read_netcon_tcp_rows(PORT)if r['State']=='Listen']
        io.require(listeners and {r['OwningProcess']for r in listeners}=={process.pid},'Dedicated NetCon owner differs')
        text='';marker='DEDICATED_PROBE_'+uuid.uuid4().hex
        while time.monotonic()<deadline:
            send('echo '+marker,'status');text+=read(1)
            io.require(len(text)<2*1024**2,'Bounded startup log required')
            if marker in text and 'de_nuke'in text and ('Created physics for de_nuke'in text or 'map 'in text or 'map:'in text):break
        else:raise ValueError('Dedicated map/status was not observed')
        result.update(state='startup_observed',status_reply=text[-12000:]);save()
        read(3)
        result['memory_loaded']=memory_snapshot(process.pid);save()
    except Exception as error:
        result.update(state='failed',error=str(error));save()
    finally:
        if process is not None and process.poll()is None:
            result['owned_shutdown']={}
            try:quit_and_wait(process,connection,send,log,result['owned_shutdown'])
            except Exception as error:result.update(state='failed',shutdown_error=str(error))
        if connection is not None:connection.close()
        log.close()
        result.update(owned_process_closed=process is None or process.poll()is not None,
            process_exit_code=process.returncode if process else None,
            runtime_unchanged=all(io.pin(ref['path'])==ref for ref in refs),
            memory_after=memory_snapshot(),elapsed_seconds=round(time.monotonic()-started,3))
        if not result['owned_process_closed']or result['process_exit_code']!=0 or not result['runtime_unchanged']:
            result['state']='failed'
        save()
    print(json.dumps({k:result.get(k)for k in ['state','error','pid','owned_process_closed','process_exit_code']}))
    return 0 if result['state']=='startup_observed'else 1


if __name__=='__main__':
    raise SystemExit(main())

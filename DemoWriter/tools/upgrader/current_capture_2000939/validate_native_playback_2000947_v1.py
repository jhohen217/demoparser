"""Validate natural playback and fenced exact seeks in an owned CS2 session."""
import argparse
import hashlib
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
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..read_netcon_tcp_rows_winapi_v1 import read_netcon_tcp_rows


STABLE_SEEK_MODE = 'exact-paused-resume.v1'


def passed(report, seeks):
    return (report.get('state')=='completed_observations' and report.get('natural_end_observed') is True and
            not report.get('fatal_lines') and report.get('owned_process_closed') is True and
            report.get('process_exit_code')==0 and report.get('source_unchanged') is True and
            report.get('runtime_unchanged') is True and report.get('version_unchanged') is True and
            report.get('alias_removed') is True and
            [(s['target'],s['acknowledged']) for s in report.get('seeks',[])]==[(t,True) for t in seeks] and
            (report.get('seek_mode') is None or report['seek_mode'] == STABLE_SEEK_MODE and
             all(s.get('actual_paused_label') == s['target'] and s.get('stable_paused_label') is True
                 for s in report.get('seeks',[]))))


def exact_seeks_passed(report,seeks):
    return (report.get('state')=='completed_observations' and report.get('exact_seeks') is True and
            report.get('seeks_only') is True and not report.get('fatal_lines') and
            report.get('owned_process_closed') is True and report.get('process_exit_code')==0 and
            all(report.get(k) is True for k in ('source_unchanged','runtime_unchanged','version_unchanged','alias_removed')) and
            [(s['target'],s.get('actual_paused_label'),s.get('stable_paused_label')) for s in report.get('seeks',[])]==
            [(t,t,True) for t in seeks])


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest().upper()


def console_cursor(path):
    try:
        with path.open('rb') as stream:
            end = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, end-4096))
            return end, stream.read()
    except FileNotFoundError:
        return 0, b''


def new_console_bytes(stream, cursor):
    offset, tail = cursor
    stream.seek(offset-len(tail))
    if tail and stream.read(len(tail)) == tail:
        return stream.read(), 'appended'
    stream.seek(0)
    return stream.read(), 'fresh_or_reset'


def seek_observation_seconds(tick, last_tick):
    """Leave headroom before EOF so a following backward seek remains possible."""
    io.require(0 <= tick <= last_tick, 'Seek must be inside the demo')
    return min(2., (last_tick - tick) / 256.)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--demo', type=Path, required=True)
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--last-tick', type=int, default=6570)
    p.add_argument('--playback-timescale',type=int,default=4,
                   help='Positive demo_timescale for natural traversal. Seek resumes run at 1x.')
    p.add_argument('--exact-seeks-only',action='store_true',help='Separate paused-label gate; does not claim full traversal')
    p.add_argument('--opening-tick',type=int,choices=[0,1],default=1,help='First usable checkpoint: full matches0, saved round clips1')
    p.add_argument('--seeks', type=int, nargs='+', default=[1,1000,3840,3841,4800,1000,6200])
    a = p.parse_args()
    if a.playback_timescale <= 0:
        p.error('--playback-timescale must be positive')
    fresh_directory(a.out)
    io.require(a.last_tick>0 and all(0<=t<=a.last_tick for t in a.seeks),'Bounded requested demo ticks required')
    io.require((a.build/'game').resolve()==io.GAME.resolve(),'Installed runtime required')
    io.ordinary_path(a.demo,(io.ROOT,io.BUNDLE,io.SCRATCH))
    io.require(not any(r['State']=='Listen' for r in read_netcon_tcp_rows(31397)),'Another session owns NetCon')
    a.out.mkdir(exist_ok=False)
    exe = a.build / 'game/bin/win64/cs2.exe'
    config = a.build / 'game/csgo/steam.inf'
    from ..external_cs2_upgrader_v1 import read_header, recorded_map
    map_name = recorded_map(read_header(a.demo))
    source_hash = sha(a.demo)
    runtime_hash = sha(exe)
    version = config.read_text()
    version_hash=sha(config)
    check = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                            'if(Get-Process cs2 -ErrorAction SilentlyContinue){exit 1}'], capture_output=True)
    if check.returncode:
        raise RuntimeError('Existing CS2 process')
    token = 'r22external_' + uuid.uuid4().hex
    staged = a.build / ('game/csgo/' + token + '.dem')
    staged.hardlink_to(a.demo)
    console = a.build / 'game/csgo/console.log'
    cursor = console_cursor(console)
    process = None
    sock = None
    report = dict(map_name=map_name, source=str(a.demo), source_sha256=source_hash, runtime=str(exe), runtime_sha256=runtime_hash,
                  producer=io.pin(__file__),steam_inf=version,frames_saved=0,dll_injection=False,
                  process_memory_writes=0,engine_function_calls=0,seeks=[],state='starting',alias=str(staged))
    report.update(exact_seeks=a.exact_seeks_only,seeks_only=a.exact_seeks_only)
    if not a.exact_seeks_only:
        report['seek_mode'] = STABLE_SEEK_MODE
    launched = time.monotonic()
    log = (a.out / 'netcon.private.log').open('w', encoding='utf8')

    def save():
        temp = a.out / 'result.tmp'
        temp.write_text(json.dumps(report, indent=2), encoding='utf8')
        temp.replace(a.out / 'result.json')

    def send(*cmds):
        for cmd in cmds:
            log.write('SENT: ' + cmd + '\n'); log.flush()
            sock.sendall((cmd + '\n').encode())

    def read(seconds, *, until_marker=None):
        until = time.monotonic() + seconds
        result = ''
        while time.monotonic() < until:
            if process.poll() is not None:
                raise RuntimeError('Owned CS2 exited with ' + str(process.returncode))
            sock.settimeout(min(.5, max(.01, until - time.monotonic())))
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            if not data:
                raise RuntimeError('Native console closed')
            text = data.decode('utf8', 'replace')
            log.write(text); log.flush(); result += text
            if any(s in result for s in ('FATAL ERROR', 'REPLAY_INCOMPATIBLE', 'NETWORK_DISCONNECT_MESSAGE_PARSE_ERROR', "Netchan 'DEMO' closed unexpectedly:")):
                raise RuntimeError('Native playback error: ' + result[-1800:])
            if until_marker is not None and until_marker in result:
                break
        return result

    def load():
        send('demo_timescale 1')
        send('playdemo ' + token)
        text = ''
        paused = False
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            text += read(1)
            if not paused and 'SetIgnorePacketsForResourceLoading(true)' in text:
                send('demo_pause')
                paused = True
            if re.search(r'Created physics for ' + re.escape(map_name) + r'(?![A-Za-z0-9_/-])', text):
                send('demo_pause', 'demo_info', 'version')
                text += read(5)
                send('demo_pause', 'demo_marktick')
                text += read(2)
                return text
        raise RuntimeError('Map load not observed')

    try:
        startup = subprocess.STARTUPINFO()
        startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        report['launch_args'] = ['-insecure', '-novid', '-nojoy', '-nosound', '-windowed', '-w', '1136', '-h', '640',
                                 '-console', '-condebug', '-netconport', '31397']
        with (a.out / 'process.private.log').open('wb') as childlog:
            process = subprocess.Popen([str(exe), *report['launch_args']], cwd=exe.parent,
                                       stdout=childlog, stderr=subprocess.STDOUT, startupinfo=startup)
        report['pid'] = process.pid; save()
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('Owned CS2 exited before NetCon')
            try:
                sock = socket.create_connection(('127.0.0.1', 31397), timeout=1)
                break
            except OSError:
                time.sleep(.5)
        if sock is None:
            raise RuntimeError('NetCon unavailable')
        listeners=[r for r in read_netcon_tcp_rows(31397) if r['State']=='Listen']
        io.require(len(listeners)==1 and listeners[0]['OwningProcess']==process.pid,'Console listener is not owned by this run')
        deadline = time.monotonic() + 120
        ready = ''
        while time.monotonic() < deadline:
            send('echo R22_EXTERNAL_READY')
            ready += read(3)
            if 'R22_EXTERNAL_READY' in ready:
                break
        else:
            raise RuntimeError('NetCon readiness missing')
        report['opening'] = load(); report['state'] = 'playing'; save()
        # Full initial traversal from the opening, then independently acknowledged seeks.
        if not a.exact_seeks_only:
            send('demo_timescale .01', 'demo_goto ' + str(a.opening_tick) + ' 0 1')
            report['natural_opening_barrier'] = wait_exact_seek(send, read, a.opening_tick)
            send('demo_pause', 'demo_marktick')
            marks = re.findall(r'Marked tick (\d+) in', read(.3))
            io.require(marks == [str(a.opening_tick)], 'Natural traversal must start at the exact opening label')
            report['natural_opening_tick'] = a.opening_tick
            report['natural_timescale']=a.playback_timescale
            # Allow time for an engine or CPU cap. Finish on the real EOF marker.
            timeout = max(35, (a.last_tick-a.opening_tick) / (64 * min(a.playback_timescale, 16)) + 30)
            report['natural_observation_limit_seconds'] = timeout
            save()
            started = time.monotonic()
            send('demo_timescale '+str(a.playback_timescale), 'demo_resume')
            text = read(timeout, until_marker='Demo playback finished (')
            elapsed = time.monotonic() - started
            report['natural_end_observed'] = 'Demo playback finished (' in text
            report['natural_traversal_seconds'] = elapsed
            if report['natural_end_observed']:
                report['natural_effective_timescale'] = (a.last_tick-a.opening_tick) / (64 * elapsed)
            send('demo_pause', 'demo_info', 'demo_marktick')
            text += read(2)
            report['natural_terminal_diagnostics'] = text[-5000:]
            save()
            io.require(report['natural_end_observed'], 'Natural playback did not reach EOF within the observation limit')
            report['reload'] = load()
        for tick in a.seeks:
            if a.exact_seeks_only:
                attempts=[]
                for attempt in range(5):
                    barriers=[]
                    for destination in (a.opening_tick,tick):
                        send('demo_timescale .01','demo_goto '+str(destination)+' 0 1')
                        barriers.append(wait_exact_seek(send,read,destination))
                    send('demo_pause','demo_marktick');labels=re.findall(r'Marked tick (\d+) in',read(.3))
                    io.require(len(labels)==1,'One exact paused label required');actual=int(labels[0]);attempts.append(actual)
                    if actual==tick:break
                send('demo_marktick');stable=re.findall(r'Marked tick (\d+) in',read(.3))==[str(tick)]
                report['seeks'].append(dict(target=tick,acknowledged=all(b['completion_acknowledged'] for b in barriers),seek_completion_barriers=barriers,actual_paused_label=actual,
                                           stable_paused_label=stable,attempt_labels=attempts));save()
                io.require(actual==tick and stable,'Exact paused seek label differs from request')
                continue
            # A skip acknowledgement describes the request. The paused clock is
            # the witness for where playback actually landed.
            send('demo_timescale .01', 'demo_goto ' + str(tick) + ' 0 1')
            barrier = wait_exact_seek(send, read, tick)
            seconds=seek_observation_seconds(tick,a.last_tick)
            send('demo_timescale 1')
            text = ''
            if seconds:
                send('demo_resume')
                text += read(seconds)
            send('demo_pause')
            text += read(.3)
            report['seeks'].append(dict(target=tick, acknowledged=True,
                                       actual_paused_label=tick, stable_paused_label=True, seek_barrier=barrier,
                                       resumed_observation_seconds=seconds,diagnostics=text[-3000:]))
            save()
        report['state'] = 'completed_observations'
    except Exception as e:
        report['state'] = 'failed'; report['error'] = str(e)
    finally:
        if process and process.poll() is None:
            try:
                from .owned_netcon_shutdown_2000943_v1 import quit_and_wait
                report['owned_shutdown']={}
                quit_and_wait(process,sock,send,log,report['owned_shutdown'])
            except Exception as error:
                report.update(state='failed',shutdown_error=str(error))
        if sock:
            sock.close()
        log.close()
        if console.exists():
            with console.open('rb') as f:
                raw, report['console_log_capture'] = new_console_bytes(f, cursor)
            (a.out / 'console.private.log').write_bytes(raw)
            report['fatal_lines'] = [s for s in raw.decode('utf8', 'replace').splitlines()
                                     if any(w in s for w in ('FATAL ERROR', 'NETWORK_DISCONNECT_MESSAGE_PARSE_ERROR', "Netchan 'DEMO' closed unexpectedly:"))]
        report['owned_process_closed'] = not process or process.poll() is not None
        report['process_exit_code'] = process.returncode if process else None
        report['elapsed_seconds'] = round(time.monotonic() - launched, 2)
        report['source_unchanged'] = sha(a.demo) == source_hash
        report['runtime_unchanged'] = sha(exe) == runtime_hash
        report['version_unchanged'] = sha(config) == version_hash
        if staged.exists() and os.path.samefile(staged, a.demo) and sha(staged) == source_hash:
            # Only the owned alias link is removed; the canonical candidate remains.
            subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                            'Remove-Item -LiteralPath $env:R22_OWNED_ALIAS -ErrorAction Stop'],
                           env={**os.environ, 'R22_OWNED_ALIAS': str(staged)}, check=True, capture_output=True)
        report['alias_removed'] = not staged.exists()
        save()
    print(json.dumps({k: v for k, v in report.items() if k not in ('opening', 'reload', 'seeks', 'natural_terminal_diagnostics')}))
    return 0 if (exact_seeks_passed(report,a.seeks) if a.exact_seeks_only else passed(report,a.seeks)) else 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Drain an owned NetCon connection while waiting for normal client shutdown.

An unread console stream can back up during disconnect/menu initialization.
Only the retained owned Popen is observed; this helper never terminates it.
"""
import socket
import subprocess
import time


def quit_and_wait(process,connection,send,log,record,*,timeout=20):
    if process.poll()is not None:return
    record.update(quit_sent=False,netcon_bytes_drained=0,netcon_eof=False,timeout_seconds=timeout)
    if connection is not None:
        send('quit');record['quit_sent']=True
    started=time.monotonic();deadline=started+timeout
    channel=connection
    while process.poll()is None:
        now=time.monotonic();remaining=deadline-now;record['wait_seconds']=round(now-started,3)
        if remaining<=0:raise subprocess.TimeoutExpired(process.args,timeout)
        if channel is None:
            try:process.wait(timeout=min(.1,remaining))
            except subprocess.TimeoutExpired:pass
            continue
        channel.settimeout(min(.1,remaining))
        try:data=channel.recv(262144)
        except socket.timeout:continue
        except OSError as error:
            record['netcon_shutdown_read_error']=str(error);channel=None;continue
        if not data:
            record['netcon_eof']=True;channel=None;continue
        text=data.decode('utf8','replace');log.write(text);log.flush()
        record['netcon_bytes_drained']+=len(data)
        if any(token in text for token in ('FATAL ERROR','NETWORK_DISCONNECT_MESSAGE_PARSE_ERROR')):
            raise ValueError('Native failure during owned shutdown')

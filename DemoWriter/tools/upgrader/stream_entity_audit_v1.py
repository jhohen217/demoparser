"""Consume entity-auditor JSON arrays without retaining a full raw export."""
import codecs
import itertools
import json
from operator import itemgetter
import subprocess
import threading


def rows(stream, *, maximum=64*1024**2, item_limit=2*1024**2, chunk_size=65536):
    decoder=json.JSONDecoder(); text_decoder=codecs.getincrementaldecoder('utf8')()
    buffer=''; state='start'; total=0; eof=False
    while True:
        buffer=buffer.lstrip()
        if state=='done':
            if buffer: raise ValueError('Trailing data after audit array')
            if eof:return
        elif buffer:
            if state=='start':
                if buffer[0]!='[':raise ValueError('Entity audit must be a JSON array')
                buffer=buffer[1:];state='value_or_end';continue
            if state in ('value_or_end','comma_or_end') and buffer[0]==']':
                buffer=buffer[1:];state='done';continue
            if state=='comma_or_end':
                if buffer[0]!=',':raise ValueError('Missing audit row separator')
                buffer=buffer[1:];state='value';continue
            if state in ('value_or_end','value'):
                try:value,end=decoder.raw_decode(buffer)
                except json.JSONDecodeError:
                    if eof:raise ValueError('Truncated or invalid audit row') from None
                else:
                    if not isinstance(value,dict):raise ValueError('Entity audit row must be an object')
                    if end>item_limit:raise ValueError('Audit row exceeds bound')
                    buffer=buffer[end:];state='comma_or_end';yield value;continue
        if eof:raise ValueError('Incomplete audit array')
        if len(buffer)>item_limit:raise ValueError('Audit row exceeds bound')
        block=stream.read1(chunk_size)
        total+=len(block)
        if total>maximum:raise ValueError('Entity audit exceeds bounded batch size')
        eof=not block
        buffer+=text_decoder.decode(block,final=eof)


def read_json_lines(stream, *, row_limit=2*1024**2):
    while line := stream.readline(row_limit+1):
        if len(line)>row_limit or not line.endswith(b'\n'):
            raise ValueError('Oversize or incomplete resident audit row')
        row=json.loads(line)
        if not isinstance(row,dict):raise ValueError('Resident audit row must be an object')
        yield row


def write_query_groups(stream,queries):
    """Write an ordered iterator without materializing a match-wide query list."""
    for _,group in itertools.groupby(queries,key=itemgetter('tick')):
        stream.write(json.dumps(dict(queries=list(group)),separators=(',',':'))+'\n')


def run(command, error_path, *, timeout=120, decode=rows):
    """A deadline kills only this owned auditor; errors never leave it running."""
    expired=threading.Event()
    with error_path.open('wb') as error_stream:
        process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=error_stream)
        def expire():
            expired.set()
            if process.poll() is None:process.kill()
        timer=threading.Timer(timeout,expire);timer.daemon=True;timer.start()
        try:
            yield from decode(process.stdout)
            code=process.wait()
            if expired.is_set():raise ValueError('Owned entity audit timed out')
            if code:
                with error_path.open('rb') as error_input:
                    error_input.seek(max(0,error_path.stat().st_size-8192))
                    detail=error_input.read().decode('utf8','replace')
                raise ValueError('Entity audit failed: '+detail)
        finally:
            timer.cancel()
            if process.poll() is None:process.kill()
            process.wait();process.stdout.close()

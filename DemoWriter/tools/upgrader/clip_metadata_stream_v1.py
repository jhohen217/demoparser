"""Read compact clip events in bounded batches; no extracted resource files."""
import json
import math
import os
import struct
import subprocess
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import compiled_name


FIELDS=frozenset(('m_skeleton','m_nNumFrames','m_flDuration','m_syncTrack','m_events','m_bIsAdditive'))


def validate_metadata(value):
    io.require(type(value)is dict and set(value)==FIELDS,'Exact compact clip metadata required')
    skeleton=value['m_skeleton'];frames=value['m_nNumFrames'];seconds=value['m_flDuration']
    io.require(type(skeleton)is str and skeleton.startswith('animation/')and skeleton.endswith('.vnmskel')
               and '..'not in skeleton.split('/'),'Bound clip skeleton required')
    io.require(type(frames)is int and 0<frames<=1_000_000 and type(seconds)in(int,float)
               and math.isfinite(seconds)and 0<=seconds<=6000,'Finite bounded clip timing required')
    io.require(type(value['m_bIsAdditive'])is bool and type(value['m_syncTrack'])is dict
               and type(value['m_events'])is list and len(value['m_events'])<=8192,
               'Explicit additive flag, sync track and bounded event list required')
    return value


def export_batch(requests,*,exporter,vrf_library):
    io.require(type(requests)is list and 0<len(requests)<=32,'One bounded clip batch required')
    frames=[];names=[];total=0
    for name,raw in requests:
        io.require(compiled_name(name)==name and name.endswith('.vnmclip_c')and name not in names,
                   'Unique exact compiled clip names required')
        io.require(type(raw)is bytes and 0<len(raw)<=16*1024**2,'Bounded compiled clip bytes required')
        total+=len(raw);io.require(total<=32*1024**2,'Clip batch input budget exceeded')
        names.append(name);frames.extend((struct.pack('<I',len(raw)),raw))
    environment=dict(os.environ,TEMP=str(io.SCRATCH),TMP=str(io.SCRATCH),DOTNET_CLI_TELEMETRY_OPTOUT='1')
    run=subprocess.run(['dotnet',str(Path(exporter)),str(Path(vrf_library))],input=b''.join(frames),
                       capture_output=True,timeout=60,env=environment)
    io.require(run.returncode==0,'Clip metadata helper failed: '+run.stderr[-2000:].decode('utf8',errors='replace'))
    io.require(len(run.stdout)<=2*1024**2,'Clip batch output budget exceeded')
    lines=run.stdout.splitlines();io.require(len(lines)==len(names),'Clip response count differs from request')
    result=[]
    for ordinal,(name,line)in enumerate(zip(names,lines)):
        value=json.loads(line,object_pairs_hook=io.unique_pairs,
                         parse_constant=lambda _:(_ for _ in()).throw(ValueError('Nonfinite clip JSON')))
        io.require(type(value)is dict and set(value)=={'ordinal','metadata'}
                   and type(value['ordinal'])is int and value['ordinal']==ordinal,
                   'Clip response ordinal/shape differs from request')
        result.append(dict(name=name,metadata=validate_metadata(value['metadata'])))
    return result

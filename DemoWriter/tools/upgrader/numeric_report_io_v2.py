"""Read at most 64 MiB of bounded full-pose numeric evidence; small-doc limits stay unchanged."""
import hashlib
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io


def document(path):
    ref,_=io.opened(path,64*1024**2,keep=False)
    with Path(ref['path']).open('rb') as stream:raw=stream.read(ref['bytes']+1)
    io.require(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest().upper()==ref['sha256'] and
               io.pin(path)==ref,'Numeric report changed during bounded read')
    value=json.loads(raw,object_pairs_hook=io.unique_pairs,
                     parse_constant=lambda _:(_ for _ in ()).throw(ValueError('Nonfinite numeric JSON')))
    return ref,value

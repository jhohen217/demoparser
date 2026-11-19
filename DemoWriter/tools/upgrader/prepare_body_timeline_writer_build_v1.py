"""Prepare a new whole-history writer from the exact retained isolated library."""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .prepare_qangle_writer_build_v1 import sha


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    base=io.SCRATCH/'packet-field-reader-build-20261119-v3'
    ref,receipt=io.document(base/'source-receipt.json')
    a.out.mkdir();source=a.out/'source';source.mkdir();outputs={}
    for relative,entry in receipt['outputs'].items():
        relative=relative.replace('\\','/')
        io.require(relative not in outputs,'Unique normalized retained source path required')
        old=base/'source'/relative;io.ordinary_path(old,(io.SCRATCH,));data=old.read_bytes()
        io.require(dict(bytes=len(data),sha256=sha(data))==entry,'Retained isolated source changed')
        path=source/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        outputs[relative]=entry
    extension=Path(__file__).parent/'rust/schedule_body_timeline_v1.rs'
    raw=extension.read_bytes();relative='src/bin/schedule-body-timeline-v1.rs'
    io.require(relative not in outputs,'New binary name required')
    (source/relative).write_bytes(raw);outputs[relative]=dict(bytes=len(raw),sha256=sha(raw))
    doc=dict(schema='body-timeline-writer-isolated-source.v1',producer=io.pin(__file__),
        base_source_receipt=ref,extension=io.pin(extension),outputs=outputs,source=str(source),
        root_library_unchanged=True,
        scope='Only a new bounded whole-history CLI; existing generation/schema/readback/create guards unchanged. No native or production qualification.')
    with (a.out/'source-receipt.json').open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(source=str(source),outputs=len(outputs))))


if __name__=='__main__':main()

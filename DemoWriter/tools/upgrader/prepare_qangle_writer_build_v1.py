"""Prepare an isolated angle-writer extension without changing dirty library sources.

Cargo runs separately. The receipt binds every copied Rust input and the local
parser/protobuf dependency sources; generated products stay on Dockcase.
"""
import argparse
import hashlib
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory

def sha(data): return hashlib.sha256(data).hexdigest().upper()

def replace_once(text, old, new):
    io.require(text.count(old) == 1, 'Unique guarded source seam required: '+old[:70])
    return text.replace(old, new, 1)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--boundary-sha256',required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    root=io.ROOT;package=root/'DemoWriter';inputs={};outputs={}
    boundary=(package/'src/boundary.rs').read_bytes()
    io.require(sha(boundary)==a.boundary_sha256.upper(),'Explicit current boundary identity required')
    a.out.mkdir();source=a.out/'source';source.mkdir()
    def put(relative,data):
        relative=Path(relative).as_posix()
        path=source/relative;path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb')as f:f.write(data)
        outputs[relative]=dict(bytes=len(data),sha256=sha(data))
    def read(path):
        io.ordinary_path(path,(root,))
        data=path.read_bytes();inputs[str(path.relative_to(root))]=dict(bytes=len(data),sha256=sha(data))
        return data
    for path in sorted((package/'src').rglob('*.rs')):
        put(str(path.relative_to(package)),read(path))
    put('Cargo.lock',read(package/'Cargo.lock'))
    manifest=read(package/'Cargo.toml').decode('utf8')
    for name in ('parser','csgoproto'):
        manifest=replace_once(manifest,'../src/'+name,(root/'src'/name).as_posix())
        dep=root/'src'/name
        for path in sorted((dep/'src').rglob('*.rs')): read(path)
        for file in ('Cargo.toml','build.rs'):
            if (dep/file).is_file():read(dep/file)
    put('Cargo.toml',(manifest+'\n[workspace]\n').encode())
    extensions=Path(__file__).parent/'rust'
    put('src/boundary_qangle_schedule_v1.rs',read(extensions/'qangle_schedule_encoder_v1.rs'))
    put('src/bin/schedule-body-qangle-v1.rs',read(extensions/'schedule_body_qangle_v1.rs'))
    text=boundary.decode('utf8')
    text=replace_once(text,'pub enum ScheduledScalar {','pub enum ScheduledScalar {\n    QAnglePres { angles: [f32; 3], max_abs_error: f32 },')
    marker='#[path = "boundary_pose_baseline.rs"]'
    text=replace_once(text,marker,'#[path = "boundary_qangle_schedule_v1.rs"]\nmod qangle_schedule_v1;\n\n'+marker)
    marker='            (ScheduledScalar::Bool(value), decoder) => encode_scheduled_bool(value, &decoder),'
    text=replace_once(text,marker,'            (ScheduledScalar::QAnglePres { angles, max_abs_error }, decoder) => {\n                qangle_schedule_v1::encode(angles, max_abs_error, &decoder, self.state.qf)\n            }\n'+marker)
    # This output is the only pre-created copied source rewritten by this builder.
    (source/'src/boundary.rs').write_text(text,encoding='utf8',newline='\n')
    outputs['src/boundary.rs']=dict(bytes=len((source/'src/boundary.rs').read_bytes()),sha256=sha((source/'src/boundary.rs').read_bytes()))
    config='[source.crates-io]\nreplace-with = "vendored-sources"\n[source.vendored-sources]\ndirectory = '+json.dumps((io.SCRATCH/'cargo-vendor-locked-20261117-v1').as_posix())+'\n'
    put('.cargo/config.toml',config.encode())
    io.require((package/'src/boundary.rs').read_bytes()==boundary,'Original library changed')
    receipt=dict(schema='isolated-qangle-writer-source.v1',producer=io.pin(__file__),
        inputs=inputs,outputs=outputs,boundary_sha256=a.boundary_sha256.upper(),
        original_library_unchanged=True,source=str(source),
        scope='Explicit QAnglePres only; no candidate or native qualification')
    with (a.out/'source-receipt.json').open('x',encoding='utf8')as f:json.dump(receipt,f,indent=2)
    print(json.dumps(dict(source=str(source),inputs=len(inputs),copied_files=len(outputs))))

if __name__=='__main__':main()

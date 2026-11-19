"""Repeat the causal experiment's unchanged baseline and require file identity."""
import argparse
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import EXE_SHA
from .numeric_report_io_v1 import document

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--comparison',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);ref,d=document(a.comparison)
    io.require(d['schema']=='external-body-angle-dependency.v1','Exact causal experiment required')
    source=d['conversions']['baseline']['input'];expected=d['conversions']['baseline']['output'];exe=d['converter']
    io.require(pin_demo(source['path'])==source and pin_demo(expected['path'])==expected and io.pin(exe['path'])==exe
        and exe['sha256']==EXE_SHA,'All exact baseline/tool inputs required')
    a.out.mkdir();output=a.out/'baseline-repeat.dem'
    run=subprocess.run([exe['path'],'upgrade',source['path'],'-o',str(output),'--threads','4','--full-check','-v'],
        cwd=a.out,capture_output=True,timeout=1200)
    (a.out/'conversion.log').write_bytes(run.stdout+run.stderr)
    io.require(run.returncode==0,'Repeat conversion failed')
    actual=pin_demo(output);identical=(actual['bytes'],actual['sha256'])==(expected['bytes'],expected['sha256'])
    io.require(io.pin(a.comparison)==ref and pin_demo(source['path'])==source and io.pin(exe['path'])==exe,'Repeat inputs changed')
    result=dict(schema='external-conversion-repeat.v1',producer=io.pin(__file__),comparison=ref,converter=exe,
        prepared_source=source,expected=expected,actual=actual,returncode=run.returncode,whole_file_byte_identical=identical,
        scope='One same-input repeat with four threads; not proof of universal determinism',conversion_qualified=False)
    with (a.out/'repeat.json').open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out/'repeat.json'),whole_file_byte_identical=identical)))
    io.require(identical,'Baseline repeat differs: causal attribution must be withheld')

if __name__=='__main__':main()

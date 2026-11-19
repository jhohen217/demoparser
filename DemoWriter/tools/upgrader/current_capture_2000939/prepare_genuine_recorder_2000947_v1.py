"""Create the current-build genuine SourceTV recorder; no native execution."""
import argparse
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase receipt required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    root=Path(__file__).parent;outputs=[]
    names=['readonly_weapon_identity_v1','readonly_control_trace_v1','planned_command_phase_v1',
           'planned_weapon_control_v9','capture_planned_weapon_control_v9']
    for name in names:
        prefix,version=name.rsplit('_',1)
        old=root/(prefix+'_2000946_'+version+'.py');new=root/(prefix+'_2000947_'+version+'.py')
        text=old.read_text(encoding='utf8').replace('2000946','2000947')
        if new.exists():io.require(new.read_bytes()==text.encode('utf8'),'Existing genuine recorder port differs')
        else:
            with new.open('x',encoding='utf8',newline='') as f:f.write(text)
        outputs.append(dict(previous_source=io.pin(old),source=io.pin(new)))
    value=dict(schema='genuine-recorder-source-port.2000947.v1',producer=io.pin(__file__),outputs=outputs,
        identity_profile=io.pin(root.parent/'profiles/weapon_identity_2000947.json'),native_execution=False,
        frames_saved=0,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='') as f:json.dump(value,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),source_modules=len(outputs))))


if __name__=='__main__':
    main()

"""Add a failure-evidence envelope around the frozen evaluated-cache readers."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import read_owned_evaluated_pose_cache_14188_v1 as full
from tools.weapon_zoo import read_owned_evaluated_body_cache_14188_v1 as body

def execute(args):
    reader=body if args.reader=='body' else full
    full.helper.raw.safe.safe_output(args.output)
    try:
        result=reader.capture(args)
    except Exception as error:
        row={'schema':('owned-evaluated-body-cache-failure.14188.v1' if args.reader=='body'
                       else 'owned-evaluated-pose-cache-failure.14188.v1'),
             'original_output':str(args.output),'measurement_unadmitted':True,'acceptance':False,
             'error':{'type':type(error).__name__,'message':str(error)}}
        for key in ('engine_pause_two_pass_evidence','evaluated_pose_cache_evidence',
                    'evaluated_cache_evidence','body_cache_evidence'):
            if hasattr(error,key): row[key]=getattr(error,key)
        try:
            sidecar=full.helper.raw.safe.safe_output(args.output)
            full.helper.raw.safe.save_failure(sidecar,full.helper.copy(row))
        except Exception as retention:
            print('Evaluated-cache failure retention failed: '+str(retention),file=sys.stderr)
        raise
    with args.output.open('x',encoding='utf-8') as stream:
        json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps({'output':str(args.output),'sha256':full.sha(args.output),'acceptance':False,'images':0}))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reader',choices=('full','body'),required=True)
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--expected-process-start-utc-ticks',type=int,required=True)
    parser.add_argument('--owner-token',required=True)
    parser.add_argument('--contract',type=Path,required=True)
    parser.add_argument('--contract-sha256',required=True)
    parser.add_argument('--output',type=Path,required=True)
    execute(parser.parse_args())

if __name__=='__main__': main()

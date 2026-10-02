"""Fail-only retention of original controller clock samples. No additional reads."""
import argparse, importlib.util, json, sys, traceback
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
CONTROLLER = Path(__file__).with_name('read_owned_controller_names_14188_v1.py')
CONTROLLER_SHA = 'F9B1673983676CD2AF22EF05A592A040526CF2EC339F46F15E39DF6DC4386136'
BUILD = ROOT/'tools/native_build_14188.py'
BUILD_SHA = 'C8574621B90B25A7FF45554BEB951A589FACE00B1CD1B2A90C4A59FEA4FB96E9'
SAFE = ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/read_world_failure_evidence_14188_v1.py'
SAFE_SHA = '3C602934AF17DF80140506A9E0AEA262D0DB1F08EF5376BE658F1C35C859F4C9'

def load(path, name):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

safe = load(SAFE,'controller_clock_failure_safe')
safe.require(safe.sha(SAFE)==SAFE_SHA,'Frozen safe-output wrapper changed')

def verify():
    pins = {str(CONTROLLER):CONTROLLER_SHA,str(BUILD):BUILD_SHA,str(SAFE):SAFE_SHA}
    for path,pin in pins.items():
        safe.require(safe.sha(path)==pin,'Frozen controller clock input changed: '+path)
    return pins

def invoke(module,argv,output):
    pins = verify()
    safe.require(Path(module.__file__).resolve()==CONTROLLER.resolve(),'Foreign controller module')
    safe.require(sys.getprofile() is None,'Existing profiler refused')
    sidecar = safe.safe_output(output)
    sys.path.insert(0,str(ROOT/'tools'))
    import native_build_14188 as build
    code = build.Reader.verified_client_clock.__code__
    safe.require(Path(code.co_filename).resolve()==BUILD.resolve(),'Foreign clock implementation')
    rows = []
    retention_errors = []
    def observer(frame,event,arg):
        if event!='return' or frame.f_code is not code:
            return
        try:
            safe.require(len(rows)<32,'Clock return observation cap exceeded')
            values = {k:safe.json_copy(frame.f_locals[k],[0]) for k in
                      ('client','pointer','first','second','path','digest') if k in frame.f_locals}
            first,second = values.get('first'),values.get('second')
            row = {'existing_locals':values,'returned_normally':arg is not None}
            if isinstance(first,dict) and isinstance(second,dict):
                row['changed_cursor_fields'] = [k for k in ('time','native_tick') if first.get(k)!=second.get(k)]
                row['raw_frame_changed'] = first.get('frame')!=second.get('frame')
            rows.append(row)
        except Exception as ex:
            if len(retention_errors)<8:retention_errors.append({'type':type(ex).__name__,'message':str(ex)})
    original_argv = sys.argv
    try:
        sys.argv = [str(CONTROLLER),*argv]
        sys.setprofile(observer)
        try:
            module.main()
        except Exception as original:
            # Original main has already unwound capture's Reader.close finally.
            sys.setprofile(None)
            try:
                frames=[]
                tb=original.__traceback__
                while tb:
                    f=tb.tb_frame
                    if f.f_code.co_name=='capture' and Path(f.f_code.co_filename).resolve()==CONTROLLER.resolve():
                        values={k:safe.json_copy(f.f_locals[k],[0]) for k in ('owner','modules','pins','system','client','clock') if k in f.f_locals}
                        frames.append({'function':'capture','line':tb.tb_lineno,'existing_locals':values})
                    tb=tb.tb_next
                evidence={'schema':'owned-controller-clock-failure-evidence.14188.v1',
                    'original_output':str(output),'argv':argv,'source_pins':pins,
                    'wrapper':{'path':str(Path(__file__)),'sha256':safe.sha(Path(__file__))},
                    'failure':{'type':type(original).__name__,'message':str(original),'traceback':''.join(traceback.format_exception(original))},
                    'clock_return_observations':rows,'retention_errors':retention_errors,'frames':frames,
                    'measurement_unadmitted':True,'acceptance':False,'pass':False,
                    'additional_process_reads':0,'field_waivers':0,'retries':0,
                    'initial_owner_evidence_only':True,'final_owner_revalidation_completed':False,
                    'profile_restored':sys.getprofile() is None,'public_demo_tick':None}
                safe.save_failure(sidecar,evidence)
            except Exception as error:
                print('Controller-clock retention error: '+type(error).__name__+': '+str(error),file=sys.stderr)
            raise
    finally:
        sys.setprofile(None)
        sys.argv = original_argv

def main():
    parser=argparse.ArgumentParser(add_help=False)
    parser.add_argument('--output',type=Path,required=True)
    args,_=parser.parse_known_args()
    safe.safe_output(args.output)
    verify()
    module=load(CONTROLLER,'frozen_controller_clock_reader')
    invoke(module,sys.argv[1:],args.output)

if __name__=='__main__':main()

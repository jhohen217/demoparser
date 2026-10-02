"""Direct-passive query acceleration and unchanged overlapping console journal.

Qualification is inert. Session.assert_owned stays exactly the original pinned
producer function. Only its fixed CIM query and exact process-birth read use
the already qualified worker/backend. No noimage wrapper is manufactured.
"""
import ast,hashlib,importlib.util,inspect,json,subprocess,sys,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
HELPER=Path('H:/ag2-parity/native-finalization-20260930/owned-native-import-run-14188-cpu-v9-v8-producer-bound/inputs/helper/ag2-current-native-pose-capture.py')
BASE=HELPER.with_name('ag2-native-pose-capture.py')
NOIMAGE=HERE/'run_corrected_combined_noimage_14188_v14.py'
FAST=ROOT/'tools/ag2_reenact_pilot/fast_owned_guard_14188_v3.py'
WORKER_EXE=Path('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
PINS={str(HELPER):'418EDF782E75615FE3391D7AD2F67B50FF9B956B65898BFB5D5E006D3995B251',str(BASE):'2942A78B16223F49276002C2201F56294A1C84C0C46CE0EB87E7AEAEE34DE532',str(NOIMAGE):'04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841',str(FAST):'A254804B76E8617A9CA2D7601BCDF7D61F2C38CD5C0E8A37997D56E7639879CF',str(WORKER_EXE):'8BB6FA8C283B4D92120B1EF249A9B311B0F804D4CABBE9981159976C8BE76A5E'}
def require(v,m):
    if not v:raise ValueError(m)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def write(p,v):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(v,f,indent=2);f.write('\n')
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def verify():
    for p,h in PINS.items():require(sha(p)==h,'Pinned passive query input changed: '+p)
    return {**PINS,str(Path(__file__)):sha(__file__)}
verify()
fast=load(FAST,'direct_passive_exact_query_backend')
simple=load(NOIMAGE,'direct_passive_frozen_console_transport')
def code_matches(fn,path,*names):
    code=compile(Path(path).read_text(),str(path),'exec')
    for name in names:
        matches=[c for c in code.co_consts if isinstance(c,types.CodeType) and c.co_name==name]
        require(len(matches)==1,'Pinned function code missing: '+name);code=matches[0]
    return fn.__code__==code
def qualify(helper):
    pins=verify();require(Path(helper.__file__)==HELPER,'Exact passive helper path required')
    cls=helper.Session;method=cls.assert_owned;namespace=method.__globals__;base=helper.base
    require(namespace is helper.__dict__ and namespace.get('base') is base,'Direct guard globals/base identity differs')
    require(method.__closure__ is None and not hasattr(method,'_v4_original_assert') and not hasattr(method,'_v4_natural_exit_adapter'),'Direct passive guard required, not a wrapper')
    require(Path(method.__code__.co_filename)==HELPER and method.__module__==helper.__name__,'Guard does not originate from pinned helper')
    require(code_matches(method,HELPER,'Session','assert_owned'),'Actual guard code differs from pinned source')
    original=next(n for n in ast.parse(HELPER.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='Session')
    original=next(n for n in original.body if isinstance(n,ast.FunctionDef) and n.name=='assert_owned')
    require(ast.dump(ast.parse(inspect.getsource(method).strip()).body[0],include_attributes=False)==ast.dump(original,include_attributes=False),'Guard source differs')
    require(Path(base.__file__)==BASE,'Foreign passive base module')
    for name in ('game_processes','ps_json','port_owners'):
        fn=getattr(base,name,None);require(callable(fn) and getattr(fn,'__globals__',None) is base.__dict__ and Path(fn.__code__.co_filename)==BASE,'Foreign base function: '+name)
        require(code_matches(fn,BASE,name),'Actual base query code differs: '+name)
    query=ast.parse(inspect.getsource(base.game_processes));body=query.body[0].body
    require(len(body)==1 and isinstance(body[0],ast.Return) and isinstance(body[0].value,ast.Call) and isinstance(body[0].value.func,ast.Name) and body[0].value.func.id=='ps_json' and len(body[0].value.args)==1 and not body[0].value.keywords,'Fixed census query shape differs')
    require(ast.literal_eval(body[0].value.args[0])==fast.PROCESS_CENSUS_COMMAND,'Passive census differs from fixed worker query')
    ticks=helper.process_start_utc_ticks
    require(callable(ticks) and getattr(ticks,'__globals__',None) is namespace and Path(ticks.__code__.co_filename)==HELPER,'Foreign birth-time query')
    require(code_matches(ticks,HELPER,'process_start_utc_ticks'),'Actual birth-time query differs')
    return {'schema':'direct-passive-query-composition.14188.v1','source_pins':pins,'session_assert_owned_body_replaced':False,'direct_guard_globals_are_exact_helper':True,'guard_source_sha256':hashlib.sha256(inspect.getsource(method).encode()).hexdigest().upper(),'query_command':fast.PROCESS_CENSUS_COMMAND,'guard_kind':'pinned_direct_passive_producer','noimage_wrapper_claimed':False,'qualification_opens_process_or_socket':False}
def attach(helper,nc,out):
    qualification=qualify(helper);cls=helper.Session;method=cls.assert_owned;namespace=helper.__dict__;base=helper.base
    require(type(nc.session) is cls,'Actual session is not the qualified direct passive class')
    old_ticks=namespace['process_start_utc_ticks'];old_query=base.ps_json;original_close=nc.close
    worker=fast.CimWorker(executable=WORKER_EXE);native_reader=fast.process_start_utc_ticks
    def birth(pid):
        try:return native_reader(pid)
        except fast.FastGuardError as ex:raise subprocess.CalledProcessError(1,['GetProcessTimes',str(pid)],output=str(ex)) from ex
    installed=False
    try:
        require(not worker.closed and worker.proc.poll() is None,'Persistent fixed-query worker not live')
        require(cls.assert_owned is method and namespace['process_start_utc_ticks'] is old_ticks and base.ps_json is old_query,'Query backend changed before installation')
        base.ps_json=worker.query_json;namespace['process_start_utc_ticks']=birth;installed=True
        row={**qualification,'adapter':'direct-passive-owned-query-console.14188.v1','owner_checks_weakened':False,'one_fixed_cim_query_only':True,'powershell5_worker_path':str(WORKER_EXE.resolve()),'worker_executable_sha256':PINS[str(WORKER_EXE)],'powershell_worker_pid':worker.proc.pid,'adapter_sha256':sha(__file__),'replacements':['base.ps_json fixed census query only','process_start_utc_ticks exact GetProcessTimes conversion with original CalledProcessError category'],'original_port_query_unchanged':True}
        write(Path(out)/'passive-query-worker-installed.json',row)
    except BaseException as ex:
        if installed and namespace.get('process_start_utc_ticks') is birth:namespace['process_start_utc_ticks']=old_ticks
        if installed and base.ps_json==worker.query_json:base.ps_json=old_query
        try:worker.close()
        except BaseException as close_error:ex.add_note('Worker retirement failed: '+repr(close_error))
        raise
    finished=False
    def close():
        nonlocal finished
        if finished:return
        errors=[];r={'adapter':'direct-passive-owned-query-console.14188.v1','socket_close_error':None,'backend_identity_verified':False}
        try:
            try:original_close()
            except BaseException as ex:r['socket_close_error']={'type':type(ex).__name__,'message':str(ex)};errors.append(ex)
            try:
                require(cls.assert_owned is method and namespace.get('process_start_utc_ticks') is birth and base.ps_json==worker.query_json,'Direct passive backend changed outside adapter');r['backend_identity_verified']=True
            except BaseException as ex:r['backend_identity_error']={'type':type(ex).__name__,'message':str(ex)};errors.append(ex)
        finally:
            if namespace.get('process_start_utc_ticks') is birth:namespace['process_start_utc_ticks']=old_ticks
            if base.ps_json==worker.query_json:base.ps_json=old_query
            r['inherited_queries_restored']=namespace.get('process_start_utc_ticks') is old_ticks and base.ps_json is old_query;r['session_guard_method_unchanged']=cls.assert_owned is method
            try:r.update(worker.close())
            except BaseException as ex:r['worker_close_error']={'type':type(ex).__name__,'message':str(ex)};errors.append(ex)
            finished=True;write(Path(out)/'passive-query-worker-exit.json',r)
        if errors:raise errors[0]
        require(r['inherited_queries_restored'] and r['session_guard_method_unchanged'],'Direct passive query restoration failed')
    nc.close=close
    return original_close
def console_entry(helper):
    """Compile the exact frozen journal body in a separate composition namespace."""
    qualify(helper);source=inspect.getsource(simple.record_console_commands)
    namespace=dict(simple.__dict__);namespace['attach_fast_ownership_queries']=lambda nc,out:attach(helper,nc,out)
    exec(compile(source,str(NOIMAGE)+'::direct-passive-composition','exec'),namespace)
    entry=namespace['record_console_commands'];require(entry.__globals__ is not simple.__dict__,'Frozen noimage globals must not be modified')
    return entry
def record_console_commands(helper,nc,out,assert_owned):
    require(getattr(assert_owned,'__self__',None) is nc.session and getattr(assert_owned,'__func__',None) is helper.Session.assert_owned,'Exact direct session guard callback required')
    return console_entry(helper)(nc,out,assert_owned)

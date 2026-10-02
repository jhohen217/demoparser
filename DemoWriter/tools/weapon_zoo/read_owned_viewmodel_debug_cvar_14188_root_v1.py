"""Query one presentation cvar in the already-owned session; no control commands."""
import argparse, hashlib, importlib.util, json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'tools/weapon_zoo'))
import native_build_14188 as build
import read_owned_body_context_14188_v7 as owned
from demo_clock_runtime_snapshot_14188_v3 import snapshot
WRAPPER=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/owned_noimage_helper_14188_v1.py'
def main():
 p=argparse.ArgumentParser();p.add_argument('--session',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 owned.require(not a.out.exists(),'Create-new output required')
 data=json.loads(a.session.read_text());pins=build.verify_inputs()
 owned.require(hashlib.sha256(WRAPPER.read_bytes()).hexdigest().upper()=='066AF387A5AAEAEB2A9A1EB998661F47EAEAC13EF88728BF315E4758EE32150B','Wrapper changed')
 spec=importlib.util.spec_from_file_location('query_owned_wrapper',WRAPPER);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
 helper=w.load_helper();sess=helper.Session(a.session.parent,data['port']);nc=helper.NetCon(sess)
 reader=build.Reader(data['cs2_pid']);reply=None;failure=None;before=None;after=None
 try:
  ident=owned.owned_process(reader,data['expected_process_start_utc_ticks'],data['owner_token'])
  modules=owned.loaded_modules(reader);engine,ep=modules['engine2.dll'];client,cp=modules['client.dll']
  reader.verified_engine2_service(engine);reader.verified_client_clock(client)
  sess.assert_owned();before=snapshot(reader,engine)
  nc.connect();reply=nc.command(['cl_viewmodelsclonedasworld'],timeout=8)
  after=snapshot(reader,engine);sess.assert_owned()
  owned.require(owned.owned_process(reader,data['expected_process_start_utc_ticks'],data['owner_token'])==ident and owned.loaded_modules(reader)==modules,'Owner/modules changed')
 except Exception as ex:failure={'type':type(ex).__name__,'message':str(ex)}
 finally:
  nc.close();reader.close()
 for q in (Path(__file__),WRAPPER,ROOT/'tools/weapon_zoo/demo_clock_runtime_snapshot_14188_v3.py'):pins[str(q)]=hashlib.sha256(q.read_bytes()).hexdigest().upper()
 result={'schema':'owned-readonly-viewmodel-debug-query.14188.v1','observed_utc':datetime.now(timezone.utc).isoformat(),'pid':data['cs2_pid'],'commands':['cl_viewmodelsclonedasworld'],'reply':reply,'failure':failure,'before':before,'after':after,'pins':pins,'writes':False,'acceptance':False}
 with a.out.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
 print(json.dumps({'output':str(a.out),'reply':reply,'failure':failure}))
 return 1 if failure else 0
if __name__=='__main__':raise SystemExit(main())

"""Additive startup settling only; preserves frozen V7 and every later stage."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT_SHA='7E911EA847C547BF612BD442D6F9C079F28AAAF5E9975942D595C981A77BE400'
def transform(source):
    s=source.replace('corrected-combined-noimage-native-plan.14188.v7','corrected-combined-noimage-native-plan.14188.v8').replace('corrected-combined-noimage-run.14188.v7','corrected-combined-noimage-run.14188.v8')
    s=s.replace("    parent_v6=HERE/", "    parent_v7=HERE/'run_corrected_combined_noimage_14188_v7.py'\n    require(sha(parent_v7)=='"+PARENT_SHA+"','Frozen V7 lineage changed')\n    parent_v6=HERE/",1)
    s=s.replace('    pins[str(parent_v6)]=sha(parent_v6)','    pins[str(parent_v6)]=sha(parent_v6)\n    pins[str(parent_v7)]=sha(parent_v7)',1)
    s=s.replace("'first_load_resume':True,'preserved_v6_source_sha256'", "'first_load_resume':True,'startup_settle_seconds':20,'startup_stable_reads':3,'initial_cursor_range':[0,600],'preserved_v7_source_sha256':'"+PARENT_SHA+"','preserved_v6_source_sha256'",1)
    s=s.replace('Resume one fresh helper-owned tick0 load; never issue playdemo here.','Resume the stable early helper-owned load; never seek or issue playdemo here.',1)
    old="    initial=exact_tick(nc,0);sess.assert_owned()"
    new="    settled=nc.stable_tick(3,20);sess.assert_owned()\n    write(out/'first-load-startup-settled.json',{'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'observed_stable_tick':settled,'startup_settle_seconds':20,'startup_stable_reads':3,'allowed_initial_cursor_range':[0,600]})\n    require(type(settled) is int and 0<=settled<=600,'Stable initial cursor outside existing full-play early range')\n    initial=exact_tick(nc,settled);sess.assert_owned()"
    assert s.count(old)==1;s=s.replace(old,new)
    s=s.replace("int(matches[0][0])==0 and Path", "int(matches[0][0])==settled and Path",1)
    s=s.replace('Fresh exact candidate tick0 acknowledgement differs','Fresh exact candidate settled-tick acknowledgement differs',1)
    s=s.replace('    exact_tick(nc,0);sess.assert_owned()','    confirmed=exact_tick(nc,settled);sess.assert_owned()',1)
    s=s.replace("'stable_tick0':initial", "'stable_initial_cursor':initial,'stable_cursor_after_fresh_ack':confirmed,'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'actual_initial_tick':settled,'startup_settle_seconds':20,'startup_stable_reads':3",1)
    return s
def main():
    old=HERE/'run_corrected_combined_noimage_14188_v7.py'
    assert hashlib.sha256(old.read_bytes()).hexdigest().upper()==PARENT_SHA
    with (HERE/'run_corrected_combined_noimage_14188_v8.py').open('x',encoding='utf-8') as f:f.write(transform(old.read_text()))
if __name__=='__main__':main()

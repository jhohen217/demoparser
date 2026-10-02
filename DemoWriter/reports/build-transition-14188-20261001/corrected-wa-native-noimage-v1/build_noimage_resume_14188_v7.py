"""Additive V7 builder. Only first playback dispatch changes; V6 stays frozen."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
RESUME='''def resume_first_load(nc,helper,demo,sess,out):
    """Resume one fresh helper-owned tick0 load; never issue playdemo here."""
    sess.assert_owned();data=sess.data
    require(data.get('demo_path')==str(demo) and data.get('demo_sha256_pin','').upper()==sha(demo),'First loaded candidate path/hash differs')
    require(type(data.get('paused_after_load_demo_tick')) is int and data['paused_after_load_demo_tick']==0,'Helper did not admit fresh paused tick0')
    initial=exact_tick(nc,0);sess.assert_owned()
    text=nc.command(['demo_marktick'],timeout=8)
    write(out/'first-load-fresh-tick-ack.json',{'commands':['demo_marktick'],'reply':text,'stable_reads':initial})
    sess.assert_owned();matches=re.findall(r"Marked tick\\s+(-?\\d+)\\s+in '([^'\\r\\n]+)'",text)
    require(len(matches)==1 and int(matches[0][0])==0 and Path(matches[0][1])==demo,'Fresh exact candidate tick0 acknowledgement differs')
    exact_tick(nc,0);sess.assert_owned()
    token=data.get('owner_token');require(isinstance(token,str) and token,'Fresh owner token absent')
    marker='NOIMAGE_FIRST_RESUME_'+hashlib.sha256((token+'\\n'+str(demo)).encode()).hexdigest()[:24]
    commands=['demo_timescale 1','demo_resume','echo '+marker]
    reply=nc.command(commands,timeout=8)
    write(out/'first-load-resume-initial-reply.json',{'commands':commands,'reply':reply,'resume_dispatches':1,'playdemo_dispatches':0})
    sess.assert_owned();drained=''
    if not re.search(r'(?m)^'+re.escape(marker)+r'\\r?$',reply):
        drained=nc.drain(2.0);write(out/'first-load-resume-drain-reply.json',{'seconds':2.0,'reply':drained});sess.assert_owned()
    combined=reply+drained;count=len(re.findall(r'(?m)^'+re.escape(marker)+r'\\r?$',combined))
    row={'fresh_tick_ack':text,'stable_tick0':initial,'commands':commands,'initial_reply':reply,'drain_reply':drained,'combined_reply':combined,'resume_dispatches':1,'playdemo_dispatches':0,'fresh_resume_marker':marker,'fresh_resume_marker_count':count,'first_load_resume':True}
    write(out/'first-load-resume-acknowledgement.json',row)
    require(count==1,'Fresh once-only resume acknowledgement absent or duplicated')
    return row

'''
def transform(source):
    s=source.replace('corrected-combined-noimage-native-plan.14188.v6','corrected-combined-noimage-native-plan.14188.v7').replace('corrected-combined-noimage-run.14188.v6','corrected-combined-noimage-run.14188.v7')
    s=s.replace("    candidate=Path(candidate)\n", "    candidate=Path(candidate)\n    parent_v6=HERE/'run_corrected_combined_noimage_14188_v6.py'\n    require(sha(parent_v6)=='B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75','Frozen V6 lineage changed')\n",1)
    s=s.replace("    schedules=[{'seek':144", "    pins[str(parent_v6)]=sha(parent_v6)\n    schedules=[{'seek':144",1)
    s=s.replace("'native_execution_performed':False", "'first_load_resume':True,'preserved_v6_source_sha256':'B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75','native_execution_performed':False",1)
    s=s.replace('def restart_paused(',RESUME+'def restart_paused(',1)
    old="            reply=dispatch_playdemo(nc,helper,demo,sess.assert_owned,out,'full-play-restart',['demo_timescale 1',helper.playdemo_command(demo)])"
    new="            receipt['first_load_resume']=resume_first_load(nc,helper,demo,sess,out)\n            reply=receipt['first_load_resume']['combined_reply']"
    assert s.count(old)==1;s=s.replace(old,new)
    return s
def main():
    old=HERE/'run_corrected_combined_noimage_14188_v6.py';assert hashlib.sha256(old.read_bytes()).hexdigest().upper()=='B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75'
    with (HERE/'run_corrected_combined_noimage_14188_v7.py').open('x',encoding='utf-8') as f:f.write(transform(old.read_text()))
if __name__=='__main__':main()

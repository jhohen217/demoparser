from pathlib import Path
import hashlib
D=Path(__file__).resolve().parent
old=D/'run_corrected_combined_noimage_14188_v3.py';new=D/'run_corrected_combined_noimage_14188_v4.py'
assert hashlib.sha256(old.read_bytes()).hexdigest().upper()=='1B4555229805B96E742B2CC4330C1905A265A876165299AAB85DB96750ECE24F'
assert not new.exists()
s=old.read_bytes().decode('utf8');eol='\r\n'
def change(a,b):
    global s
    a=a.replace('\n',eol);b=b.replace('\n',eol);assert s.count(a)==1,a[:100];s=s.replace(a,b)
insert='''def record_console_commands(nc,out,assert_owned):
    original=nc.command;counter=0
    def command(commands,timeout=5.0):
        nonlocal counter
        counter+=1;path=out/('console-command-'+str(counter).zfill(5)+'.json')
        row={'commands':list(commands),'timeout':timeout,'reply':None,'error':None}
        try:
            assert_owned();row['reply']=original(commands,timeout=timeout)
        except BaseException as ex:
            row['error']={'type':type(ex).__name__,'message':str(ex)};write(path,row);raise
        # Persist the actual reply before any caller or ownership gate parses it.
        write(path,row);assert_owned();return row['reply']
    nc.command=command

def dispatch_playdemo(nc,helper,demo,assert_owned,out,label,commands):
    assert_owned();initial=nc.command(commands,timeout=30)
    write(out/(label+'-initial-reply.json'),{'commands':commands,'reply':initial})
    assert_owned();drained='';reply=initial
    if not helper.demo_loaded(reply,demo):
        # Match the frozen launch helper: one dispatch, then a bounded receive only.
        drained=nc.drain(2.0)
        write(out/(label+'-drain-reply.json'),{'seconds':2.0,'reply':drained})
        assert_owned();reply+=drained
    row={'initial_reply':initial,'drain_reply':drained,'combined_reply':reply,'playdemo_dispatches':1,'basename_acknowledged':helper.demo_loaded(reply,demo)}
    write(out/(label+'-acknowledgement.json'),row)
    require(row['basename_acknowledged'],label+' acknowledgement differs after one dispatch and bounded drain')
    return reply

'''
change('def restart_paused(nc,helper,demo,assert_owned):\n    assert_owned();reply=nc.command([helper.playdemo_command(demo)],timeout=30)\n    require(helper.demo_loaded(reply,demo),\'Post-EOF restart acknowledgement differs\')',insert+'def restart_paused(nc,helper,demo,assert_owned,out):\n    reply=dispatch_playdemo(nc,helper,demo,assert_owned,out,\'post-eof-restart\',[helper.playdemo_command(demo)])')
change('        nc=helper.NetCon(sess);nc.connect()', '        nc=helper.NetCon(sess);nc.connect()\n        record_console_commands(nc,out,sess.assert_owned)')
change("            sess.assert_owned();reply=nc.command(['demo_timescale 1',helper.playdemo_command(demo)],timeout=30)\n            require(helper.demo_loaded(reply,demo),'Full-play restart acknowledgement differs')", "            reply=dispatch_playdemo(nc,helper,demo,sess.assert_owned,out,'full-play-restart',['demo_timescale 1',helper.playdemo_command(demo)])")
change("            receipt['restart_after_eof']=restart_paused(nc,helper,demo,sess.assert_owned)","            receipt['restart_after_eof']=restart_paused(nc,helper,demo,sess.assert_owned,out)")
s=s.replace('corrected-combined-noimage-native-plan.14188.v3','corrected-combined-noimage-native-plan.14188.v4').replace('corrected-combined-noimage-run.14188.v3','corrected-combined-noimage-run.14188.v4')
new.write_bytes(s.encode('utf8'))
for stem in ['test_noimage_flow','test_noimage_control']:
    p=D/(stem+'_14188_v3.py');q=D/(stem+'_14188_v4.py');assert not q.exists()
    q.write_bytes(p.read_bytes().replace(b'run_corrected_combined_noimage_14188_v3.py',b'run_corrected_combined_noimage_14188_v4.py').replace(b'test_noimage_control_14188_v3.py',b'test_noimage_control_14188_v4.py'))
print(new,hashlib.sha256(new.read_bytes()).hexdigest().upper())

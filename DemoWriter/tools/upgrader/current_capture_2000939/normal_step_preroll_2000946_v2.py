"""Play bounded ordinary demo ticks into the original requested seek label.

No fast seek is issued here. Console and read-only playheads must agree both
before and after the engine's normal step command; overshoots are failures.
"""
import re
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .observer_preroll_2000943_v1 import PrerollStartMismatch


class PrerollTargetMismatch(ValueError):
    def __init__(self,witness):
        self.witness=witness
        super().__init__('Normal-step target mismatch: '+str(witness))


def advance_followed(send,read,observe,clock,*,start,target,mode,wire,rate):
    io.require(type(start)is int and type(target)is int and 1<=start<target<=start+8,
               'One to eight ordinary preroll ticks required')
    io.require(mode in(2,3)and type(wire)is int and 0<wire<1<<31 and .001<=rate<=.25,
               'Exact observed actor and slow normal preroll rate required')
    before=observe();initial=clock()
    io.require(before.get('mode')==mode and before.get('target_wire_handle')==wire and
        type(before.get('target_full_handle'))is int and 0<before['target_full_handle']<0xfffffffe,
        'Exact preroll observer target required')
    send('demo_marktick');text=read(.2);marked=re.findall(r'Marked tick (\d+) in',text);start_after=clock()
    if initial['normalized_tick_readonly_candidate']!=start or start_after['normalized_tick_readonly_candidate']!=start or marked!=[str(start)]:
        raise PrerollStartMismatch(dict(requested=start,before=initial,after=start_after,labels=marked))
    steps=target-start;send('demo_timescale '+str(rate),'demo_step_tick '+str(steps))
    deadline=time.monotonic()+15;seen=[start];replies=[]
    while time.monotonic()<deadline:
        reply=read(.025)
        if reply:replies.append(reply[-4096:])
        io.require(not any(x in reply for x in('Unknown command','Bad number of step ticks','Error - Not currently playing')),
                   'Native normal-step command refused')
        current=clock();label=current['normalized_tick_readonly_candidate']
        if label>target:raise PrerollTargetMismatch(dict(stage='normal_step_poll',start=start,target=target,actual=label,observed_labels=seen+[label]))
        io.require(label>=start,'Normal-step playhead moved backwards')
        if label!=seen[-1]:seen.append(label)
        if label==target:break
    else:raise ValueError('Normal-step target was not reached: '+str(dict(start=start,target=target,observed=seen)))
    # The command must pause by itself. Do not repair the ending playhead with
    # another seek, an offset or a late manual pause.
    read(.2);end_before=clock();send('demo_marktick');text=read(.2);marked=re.findall(r'Marked tick (\d+) in',text)
    after=observe();end_after=clock()
    if not(marked==[str(target)]and end_before['normalized_tick_readonly_candidate']==end_after['normalized_tick_readonly_candidate']==target):
        raise PrerollTargetMismatch(dict(stage='normal_step_ending',start=start,target=target,
            before=end_before,after=end_after,console_labels=marked,observed_labels=seen))
    io.require(after.get('mode')==mode and after.get('target_wire_handle')==wire and
        after.get('target_full_handle')==before['target_full_handle'],'Normal-step observer generation changed')
    return dict(kind='normal_demo_step_tick_preroll.2000946.v1',producer=io.pin(__file__),start_label=start,
        target_label=target,step_ticks=steps,rate=rate,observed_labels=seen,console_end_labels=marked,
        observer_before=before,observer_after=after,start_clock=initial,end_clock=end_after,
        ending_pause_verified=True,fast_seek_issued=False,measurement_label_changed=False,
        replies=replies[-8:],bone_evaluation_timestamp_qualified=False,renderer_submission_qualified=False)

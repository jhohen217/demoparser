"""Keep an observed camera selected during the last bounded native seek.

Only normal console commands and read-only witnesses are used. Advancing a
network playhead does not prove a rendered/evaluated animation phase.
"""
import re
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io


class PrerollStartMismatch(ValueError):
    def __init__(self,witness):
        self.witness=witness
        super().__init__('Preroll starting playhead differs: '+str(witness))


def advance_followed(send,read,observe,clock,*,start,target,mode,wire,rate):
    io.require(type(start)is int and type(target)is int and 1<=start<target<=start+128,
               'Bounded advancing observer preroll required')
    io.require(mode in(2,3)and type(wire)is int and 0<wire<1<<31 and .001<=rate<=1,
               'Exact observer mode/handle and bounded seek rate required')
    before=observe();start_clock=clock()
    io.require(before.get('mode')==mode and before.get('target_wire_handle')==wire,
               'Preroll observer target or camera differs')
    io.require(type(before.get('target_full_handle'))is int and 0<before['target_full_handle']<0xfffffffe,
               'Preroll observer requires an actual full generation handle')
    send('demo_marktick');text=read(.2)
    labels=re.findall(r'Marked tick (\d+) in',text)
    start_after=clock()
    if (start_clock['normalized_tick_readonly_candidate']!=start or
        start_after['normalized_tick_readonly_candidate']!=start or labels!=[str(start)]):
        raise PrerollStartMismatch(dict(requested=start,before=start_clock,after=start_after,labels=labels))
    send('demo_timescale '+str(rate),'demo_goto '+str(target)+' 0 1')
    deadline=time.monotonic()+30;text=''
    while time.monotonic()<deadline:
        text+=read(.05)
        if re.search(r'finished at tick '+str(target)+r'(?!\d)',text):break
    else:raise ValueError('Missing preroll final seek acknowledgement')
    send('demo_pause');read(.1)
    after=observe();end_clock=clock()
    io.require(after.get('mode')==mode and after.get('target_wire_handle')==wire and
               after.get('target_full_handle')==before.get('target_full_handle'),
               'Preroll observer changed across advancing seek')
    io.require(end_clock['normalized_tick_readonly_candidate']==target,'Preroll ending playhead differs')
    return dict(kind='preselected_observer_final_native_seek',start_label=start,target_label=target,
                observer_before=before,observer_after=after,start_clock=start_clock,end_clock=end_clock,
                native_animation_phase_qualified=False,renderer_submission_qualified=False)

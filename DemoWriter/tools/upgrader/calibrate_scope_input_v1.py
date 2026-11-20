"""Calibrate the typed scope-input cooldown; keep a separate held-out demo."""
import argparse
import json
from pathlib import Path
import statistics

from .build_viewmodel_draw_timing_v1 import f32
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import source_weapon_events
from .numeric_report_io_v3 import document as numeric_document
from .scope_input_timing_v1 import scope_change
from .weapon_idle_driver_v2 import driver_profile


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);docs=[io.document(p)for p in a.reference];first=docs[0][1];source=first['source'];samples={}
    io.require(pin_demo(source['path'])==source,'Unchanged calibration source required')
    client=driver_profile()['client']['sha256']
    for ref,d in docs:
        io.require(d['source']==source and d['pawn_identity']==first['pawn_identity']and d['interval']==first['interval'],
            'One calibration source/player/clock required')
        capture_ref,capture=numeric_document(d['capture']['path'])
        io.require(capture_ref==d['capture'] and capture['recorded_demo']==source
                   and capture['modules']['client.dll']['sha256']==client and capture['owned_process_closed']
                   and capture['process_exit_code']==0, 'Calibration requires a genuine recording on the selected client')
        for s in d['samples']:
            io.require(s['tick']not in samples or samples[s['tick']]==s,'Calibration overlap differs');samples[s['tick']]=s
    actions={e['tick']:'fire'if e['name']=='weapon_fire'else'reload'
        for e in source_weapon_events.read_events(Path(source['path']))if e['name']in('weapon_fire','weapon_reload')}
    observations=[];previous=None
    for tick in sorted(samples):
        s=samples[tick]
        if previous and s['active_handle']==previous['active_handle']and tick==previous['tick']+1:
            h=str(s['active_handle']);before=previous['weapon_states'][h];current=s['weapon_states'][h]
            if scope_change(before,current,previous['pawn_state'],s['pawn_state'],action=actions.get(tick)):
                io.require(current['m_iItemDefinitionIndex']==9 and current['m_iWeaponGameplayAnimState']==50,
                    'This profile requires idle AWP scope inputs')
                end=(current['m_nNextSecondaryAttackTick']+f32(current['m_flNextSecondaryAttackTickRatio']))*first['interval']
                actual=f32(current['m_flWeaponGameplayAnimStateTimestamp'])
                observations.append(dict(tick=tick,cooldown_end=end,native_state_time=actual,difference=end-actual))
        previous=s
    io.require(len(observations)>=3,'At least three actual source scope inputs required')
    cooldown=f32(round(statistics.median(x['difference']for x in observations),6))
    io.require(0<cooldown<1 and all(f32(x['cooldown_end']-cooldown)==x['native_state_time']for x in observations),
        'One typed cooldown must reconstruct every calibration timestamp')
    data=dict(schema='sniper-scope-input-profile.v1',producer=io.pin(__file__),
        client_sha256=client,calibration_source=source,
        references=[r for r,d in docs],calibration_count=len(observations),scope_cooldown_seconds=cooldown,
        observations=observations,held_out_validation_required=True,frames_saved=0)
    io.ordinary_path(a.out.parent,(io.ROOT,io.SCRATCH));io.require(not a.out.exists(),'Fresh scope calibration output required')
    with a.out.open('x')as stream:stream.write(json.dumps(data,indent=2)+'\n')
    print(json.dumps(dict(calibration_count=len(observations),scope_cooldown_seconds=cooldown,out=str(a.out))))


if __name__=='__main__':main()

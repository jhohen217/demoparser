"""Score uninterrupted draw-switch controls from source clocks and assets.

Native animation state, timestamps and vectors are outputs only. The opening
must be a source-ready static gun; no native state is used to choose its phase.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .control_ready_gun_seed_v1 import ready_static_opening
from .source_action_timing_v1 import gun_action_profile, select_action_clip
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence, compiled_kind
from .source_gameplay_timestamp_v1 import state_timestamp
from .installed_item_models_v1 import item_models
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import source_weapon_events
from .build_viewmodel_draw_timing_v1 import f32
from .dockcase_output_path_v1 import fresh_directory


def prove(references, bank):
    docs = [io.document(p) for p in references]; original = docs[0][1]
    source = original['source']; identity = original['pawn_identity']
    io.require(pin_demo(source['path']) == source, 'Unchanged closed control required')
    capture_ref, capture = io.document(original['capture']['path'])
    io.require(capture_ref == original['capture'] and capture['recorded_demo'] == source and
        capture['state'] == 'observations_collected' and capture['owned_process_closed'] and
        capture['process_exit_code'] == 0 and capture['owned_record_retired'] and capture['runtime_unchanged'] and
        len(capture['draw_switch_steps']) == len(capture['draw_switch_plan']['rows']),
        'Complete owned draw-switch recording required')
    samples = {}; entries = {}
    for _, d in docs:
        io.require(d['schema'] == 'native-viewmodel-switch-reference.v1' and d['source'] == source and
            d['pawn_identity'] == identity and d['interval'] == original['interval'] and
            d['source_lifetime_generation_verified'], 'Matching exact-generation reference required')
        for s in d['samples']:
            io.require(s['tick'] not in samples or samples[s['tick']] == s, 'Conflicting source overlap')
            samples[s['tick']] = s
        for h, e in d['weapons'].items():
            if h not in entries or int(e['tick']) < int(entries[h]['tick']): entries[h] = e
    ticks = sorted(samples)
    io.require(ticks == list(range(ticks[0],ticks[-1]+1)), 'Whole consecutive control required')
    events = source_weapon_events.read_events(Path(source['path']))
    io.require(not any(e['name'] in ('weapon_fire','weapon_reload','player_death','player_hurt') and
        ticks[0] <= e['tick'] <= ticks[-1] for e in events), 'This control must contain only draws and idle')
    items = {w['m_iItemDefinitionIndex'] for s in samples.values() for w in s['weapon_states'].values()}
    catalog = item_models(sorted(items)); names = {w['item_def_index']:w['name'] for w in catalog['items']}
    first = samples[ticks[0]]; opening_weapon = first['weapon_states'][str(first['active_handle'])]
    name = names[opening_weapon['m_iItemDefinitionIndex']]
    io.require(compiled_kind(bank,name) == 'gun' and first['pawn_state']['m_bIsScoped'] is False,
        'Source-ready unscoped gun opening required')
    _, graph, clips = bank.weapon(name)
    profile = gun_action_profile(graph,clips,weapon=name,source_ammo=opening_weapon['m_iClip1'])
    _, draw = select_action_clip(graph,clips,'actions/Actions/SM/Deploying')
    transitions = [n['m_flDuration'] for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])
        if p == 'actions/Actions/SM/Global Transitions/Idle']
    io.require(len(transitions) == 1, 'One compiled idle return required')
    opening = ready_static_opening(opening_weapon,tick=ticks[0],server_tick=first['recorded_server_tick'],
        interval=original['interval'],entry_tick=int(entries[str(first['active_handle'])]['tick']),
        draw_duration=draw['m_flDuration'],idle_duration=profile['idle']['m_flDuration'],
        settle_duration=max(transitions[0],profile['return_duration'],profile['reload_return_duration']),
        shoot_duration=profile['shoot']['m_flDuration'],actions=[])
    life = tuple(identity[k] for k in ('index','class_id','serial'))
    seq = SourceWeaponTimingSequence(bank,pawn_index=life[0],class_id=life[1],serial=life[2],
        interval=original['interval'],action_scale=1,empty_overlay_tracks=True)
    previous = None; states = {}; stamps = {}; timestamp_checks = 0; bad = []; switches = []
    for tick in ticks:
        sample = samples[tick]; h = sample['active_handle']; w = sample['weapon_states'][str(h)]
        io.require(w['m_fLastShotTime'] == 0 and w['m_bInReload'] is False and
            w['m_flWeaponActionPlaybackRate'] == 1 and w['ownership_role'] == 'owned',
            'Unmodified unfired owned source weapon required')
        weapon = names[w['m_iItemDefinitionIndex']]; kind = compiled_kind(bank,weapon)
        before = None if seq.last is None else dict(kind=seq.kind,phase=seq.last['phase'])
        seed = opening['kind'] if previous is None else 'draw' if previous != h else None
        row = seq.advance(tick=tick,identity=life,weapon_handle=h,weapon=weapon,ammo=w['m_iClip1'],seed=seed,
            server_tick=sample['recorded_server_tick'],throw_strength=w.get('m_flThrowStrength'))
        exact = row['payload'].hex() == sample['native_hex']
        state_exact = row['gameplay_state'] == w['m_iWeaponGameplayAnimState']
        if not exact or not state_exact: bad.append(dict(tick=tick,vector_exact=exact,state_exact=state_exact))
        if seed == 'draw' or previous is not None and states.get(h) != row['gameplay_state']:
            stamps[h] = state_timestamp(kind,None,server_tick=sample['recorded_server_tick'],
                interval=original['interval'],fields=w,deploy=seed == 'draw')
        states[h] = row['gameplay_state']
        if h in stamps:
            io.require(stamps[h] == f32(w['m_flWeaponGameplayAnimStateTimestamp']),
                'Source-built draw/idle scalar timestamp differs at '+str(tick)); timestamp_checks += 1
        if row['outgoing_mode']:
            old = sample['weapon_states'][str(previous)]
            io.require(row['outgoing_gameplay_state'] == old['m_iWeaponGameplayAnimState'], 'Outgoing scalar state differs')
            states[previous] = row['outgoing_gameplay_state']; stamps[previous] = stamps[h]
            io.require(stamps[previous] == f32(old['m_flWeaponGameplayAnimStateTimestamp']),
                'Outgoing scalar timestamp differs at '+str(tick)); timestamp_checks += 1
            switches.append(dict(tick=tick,outgoing=before['kind'],incoming=kind,phase=before['phase'],
                mode=row['outgoing_mode'],full_vector_exact=exact))
        io.require(seq.snapshot(tick=tick,identity=life) == row, 'Checkpoint snapshot advanced the source clock')
        previous = h
    counts = collections.Counter((s['outgoing'],s['incoming']) for s in switches if s['phase'] == 'draw')
    expected = {tuple(s['pair']) for s in capture['draw_switch_plan']['rows']}
    phase=capture['draw_switch_plan'].get('outgoing_phase','draw')
    io.require(phase in('draw','return','idle'),'Known requested switch phase required')
    phases={'draw':{'draw'},'return':{'draw_return','transition'},'idle':{'idle'}}[phase]
    phase_counts=collections.Counter((s['outgoing'],s['incoming'])for s in switches if s['phase']in phases)
    io.require(expected <= set(phase_counts) and all(phase_counts[k] >= 3 for k in expected),
        'Three actual source-observed '+phase+' interruptions per requested family pair required')
    io.require(not bad, 'Source-built complete draw-switch timeline differs: '+str(bad[:10]))
    io.require(pin_demo(source['path']) == source, 'Source changed during scoring')
    result=dict(source=source,capture=capture_ref,references=[r for r,_ in docs],item_catalog=catalog,
        opening=opening,window=[ticks[0],ticks[-1]],ticks=len(ticks),full_vectors_exact=len(ticks),
        gameplay_states_exact=len(ticks),timestamp_checks=timestamp_checks,switches=switches,
        draw_pairs=[dict(outgoing=a,incoming=b,count=n) for (a,b),n in sorted(counts.items())],
        native_gameplay_state_used_as_input=False,native_recipe_used_as_input=False,frames_saved=0)
    if phase!='draw':result.update(requested_outgoing_phase=phase,
        qualified_phase_pairs=[dict(outgoing=a,incoming=b,count=n)for(a,b),n in sorted(phase_counts.items())])
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True)
    for key in ('resource-bank','exporter','vrf-library','out'): p.add_argument('--'+key,type=Path,required=True)
    a = p.parse_args(argv); fresh_directory(a.out)
    bank = ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library)
    result = prove(a.reference,bank)
    source_names = ('source_weapon_timing_sequence_v1.py','viewmodel_timing_sequence_v1.py',
        'gun_timing_clock_v1.py','grenade_timing_clock_v1.py','knife_idle_timing_v1.py',
        'control_ready_gun_seed_v1.py','source_gameplay_timestamp_v1.py','source_action_timing_v1.py',
        'network_anim_timing_v1.py','build_viewmodel_draw_timing_v1.py','knife_attack_timing_v1.py',
        'knife_deploy_timing_v1.py','c4_timing_clock_v1.py','source_fire_clip_selection_v1.py',
        'source_reload_clip_selection_v1.py','current_graph_resource_bank_v1.py','viewmodel_sync_catalog_v1.py')
    report = dict(schema='source-draw-switch-timeline-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in source_names],resource_bank=bank.receipt(),
        result=result,conversion_qualified=False,promoted=False)
    a.out.mkdir(); (a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:result[k] for k in ('ticks','full_vectors_exact','gameplay_states_exact','timestamp_checks','draw_pairs')}))


if __name__ == '__main__': main()

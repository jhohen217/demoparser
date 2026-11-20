"""Verify the stock SSG 08 scope interrupt against independent SourceTV controls."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import f32
from .control_ready_gun_seed_v1 import ready_static_opening
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .numeric_report_io_v1 import document
from .scope_input_timing_v1 import calibrated_scope_profile, scope_change
from .source_action_timing_v1 import select_action_clip
from .source_gameplay_timestamp_v1 import state_timestamp
from .ssg08_timing_clock_v1 import StockSSG08TimingClock
from .viewmodel_sync_catalog_v1 import weapon_branches


WEAPON = 'weapon_ssg08'
STOCK_MODEL = 16214968262010341058
STOCK_GRAPH = 'animation/graphs/viewmodel/viewmodel_gun.vnmgraph+ssg08.vnmgraph'
CLIENT_SHA = '07103341BC9E0AE2C596B2929075C5094CB397D7E370EA00986C720ED72414E1'


def stock_root(root):
    entry, = [row for row in weapon_branches(root)['unresolved'] if row.get('weapons') == [WEAPON]]
    nodes = root['m_nodes']
    index = entry['state']
    state = nodes[index]
    selector = nodes[state['m_nChildNodeIdx']]
    stock, legacy = selector['m_optionNodeIndices']
    inverse, flag = selector['m_conditionNodeIndices']
    io.require(selector['_class'] == 'CNmSelectorNode::CDefinition' and
               root['m_controlParameterIDs'][flag] == 'weapon_is_legacy_model' and
               nodes[flag]['_class'] == 'CNmControlParameterBoolNode::CDefinition' and
               nodes[inverse]['_class'] == 'CNmNotNode::CDefinition' and
               nodes[inverse]['m_nInputValueNodeIdx'] == flag and stock != legacy,
               'Exact stock/legacy SSG 08 predicate required')
    projected = dict(root, m_nodes=list(nodes))
    projected['m_nodes'][index] = dict(state, m_nChildNodeIdx=stock)
    branch = weapon_branches(projected)['weapons'][WEAPON]
    io.require(branch['graph_resource'] == STOCK_GRAPH, 'Installed stock SSG 08 graph differs')
    return projected, branch


def prove(path, bank, root, branch, cooldown, *, apply_interrupt):
    ref, reference = document(path)
    capture_ref, capture = document(reference['capture']['path'])
    source, samples = reference['source'], reference['samples']
    io.require(reference['schema'] == 'native-viewmodel-switch-reference.v1' and
               reference['source_lifetime_generation_verified'] and
               reference['interval'] == 1/64 and capture_ref == reference['capture'] and
               capture['recorded_demo'] == pin_demo(source['path']) == source and
               capture['owned_process_closed'] and capture['process_exit_code'] == capture['frames_saved'] == 0 and
               capture['modules']['client.dll']['sha256'] == CLIENT_SHA and
               [r['tick'] for r in samples] == list(range(samples[0]['tick'],samples[-1]['tick']+1)),
               'Dense stock SourceTV reference on the exact installed client required')
    graph = bank.get(branch['graph_resource'])
    clips = {resource:bank.get(resource) for resource in graph['m_resources'] if resource.endswith('.vnmclip')}
    events = {}
    pawn = reference['pawn_identity']
    for event in source_weapon_events.read_events(Path(source['path'])):
        if event['name'] != 'weapon_fire' or event['keys']['weapon'] != WEAPON:
            continue
        owner = event_projection(event['keys']['userid_pawn'])
        io.require(owner['index15'] == pawn['index'] and owner['serial_low10'] == pawn['serial']&1023 and
                   event['tick'] not in events, 'Unique exact-generation SSG 08 fire required')
        events[event['tick']] = event
    clock = None
    previous = None
    scored = 0
    draw_entries = 0
    scope_witnesses = []
    mismatches = []
    for i, sample in enumerate(samples):
        tick = sample['tick']
        handle = str(sample['active_handle'])
        state = sample['weapon_states'][handle]
        if state['m_iItemDefinitionIndex'] != 40:
            clock = previous = None
            continue
        io.require(state['m_hModel'] == STOCK_MODEL and state['ownership_role'] == 'owned' and
                   state['m_flWeaponActionPlaybackRate'] == 1 and not state['m_bIsInStealthReload'] and
                   not state['m_bInReload'], 'Only owned stock SSG 08 draw, scope and fire were calibrated')
        warmup = previous is None and i>0
        if previous is None:
            io.require(not warmup or sample['outgoing_handle'] is not None,'New clock needs a recorded draw')
            clock = StockSSG08TimingClock(root,graph,clips,WEAPON,first_tick=tick,interval=1/64,action_scale=1,
                seed='draw' if warmup else 'static_idle',empty_overlay_tracks=True,initial_ammo=state['m_iClip1'])
            if not warmup:
                p = clock.profile
                _, draw = select_action_clip(graph,clips,'actions/Actions/SM/Deploying')
                ready_static_opening(state,tick=tick,server_tick=sample['recorded_server_tick'],interval=1/64,
                    entry_tick=int(reference['weapons'][handle]['tick']),draw_duration=draw['m_flDuration'],
                    idle_duration=p['idle']['m_flDuration'],settle_duration=max(p['return_duration'],p['reload_return_duration']),
                    shoot_duration=p['shoot']['m_flDuration'],actions=events.values())
            draw_entries += int(warmup)
        action = 'fire' if tick in events else None
        scope = previous is not None and scope_change(previous['weapon_states'][handle],state,
            previous['pawn_state'],sample['pawn_state'],action=action)
        phase_before = clock.phase
        interrupted = scope and phase_before == 'fire' and tick <= clock.fire_end
        computed = clock.advance(tick,action=action,ammo_after_shot=state['m_iClip1'] if action else None,
                                 scope_interrupt=apply_interrupt and interrupted)
        if scope:
            stamp = state_timestamp('gun','scope',server_tick=sample['recorded_server_tick'],interval=1/64,
                fields=state,action_data={'scope_cooldown_seconds':cooldown})
            scope_witnesses.append(dict(tick=tick,previous_phase=phase_before,interrupted=interrupted,
                resulting_phase=computed['phase'],zoom=state['m_zoomLevel'],
                timestamp_exact=stamp==f32(state['m_flWeaponGameplayAnimStateTimestamp'])))
        if not warmup:
            scored += 1
            if computed['payload'].hex()!=sample['native_hex'] or computed['gameplay_state']!=state['m_iWeaponGameplayAnimState']:
                mismatches.append(dict(tick=tick,phase=computed['phase'],predicted=computed['payload'].hex(),
                    actual=sample['native_hex'],predicted_state=computed['gameplay_state'],
                    native_state=state['m_iWeaponGameplayAnimState']))
        previous = sample
    return dict(reference=ref,source=source,scored=scored,draw_entry_exclusions=draw_entries,
                scope=scope_witnesses,mismatches=mismatches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, required=True, action='append')
    for field in ('resource-bank','exporter','vrf-library','out'):
        parser.add_argument('--'+field,type=Path,required=True)
    args = parser.parse_args()
    bank = ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    root, branch = stock_root(bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph'))
    profile_ref, profile = calibrated_scope_profile()
    results = []
    for path in args.reference:
        cooldown = profile['scope_cooldown_seconds']
        baseline = prove(path,bank,root,branch,cooldown,apply_interrupt=False)
        result = prove(path,bank,root,branch,cooldown,apply_interrupt=True)
        result['baseline_mismatched_ticks'] = [m['tick'] for m in baseline['mismatches']]
        results.append(result)
    passed = len({r['source']['sha256'] for r in results})>=2 and all(
        r['scored']>0 and not r['mismatches'] and any(s['interrupted'] for s in r['scope']) and
        all(s['timestamp_exact'] for s in r['scope']) for r in results)
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='ssg08-stock-scope-return-proof.2000948.v1',producer=io.pin(__file__),
        builders=[io.pin(Path(__file__).with_name(name)) for name in
                  ('gun_timing_clock_v1.py','ssg08_timing_clock_v1.py')],resource_bank=bank.receipt(),
        scope_profile=profile_ref,branch=branch,results=results,passed=passed,
        legacy_selector_qualified=False,converted_integration_qualified=False,promoted=False)))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())

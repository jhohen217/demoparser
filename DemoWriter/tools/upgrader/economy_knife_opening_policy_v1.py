"""Admit measured economy knife clocks for candidate source spawn reconstruction."""

from collections import Counter

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .timing_asset_binding_v1 import matches_calibration_assets


def checked(ref):
    actual, value = document(ref['path'])
    io.require(actual == ref, 'Opening clock evidence changed: ' + ref['path'])
    return value


def checked_run(ref, plan_name, build, trace_ref):
    run = checked(ref)
    plan = checked(run['weapon_probe_plan'])
    io.require(not run['failures'] and run['state'] == 'observations_collected' and run['exact_seek'] and
               run['owned_process_closed'] and run['process_exit_code'] == run['frames_saved'] == 0 and
               run['alias_removed'] and run['runtime_unchanged'] and run['source_plan_unchanged'] and
               run['demo_prediction_control']['actual'] == 1 and run['demo_prediction_control_restored'] and
               run['fps_limit_controls_restored'] and plan['candidate'] == run['demo'] == build[plan_name] and
               plan['economy_opening_trace'] == trace_ref, 'Exact owned native opening observations required')
    return run


def measured_items(path, bank, stock_ref, stock_profile, *, asset_binding=None):
    ref, evidence = document(path)
    trace_ref = evidence['trace']
    trace = checked(trace_ref)
    build = checked(evidence['build'])
    pickup = checked(trace['pickup_controls'])
    prior_ref = trace['stock_spawn_profile']
    prior = stock_profile if stock_ref == prior_ref else checked(prior_ref)
    expected_client = stock_profile['client_sha256']
    if stock_ref != prior_ref:
        io.require(asset_binding is not None and prior['vpk_sha256'] == asset_binding['original']['sha256']
                   and prior['client_sha256'] == asset_binding['original_client']['sha256']
                   and prior['first_evaluated_tick_after_spawn'] == stock_profile['first_evaluated_tick_after_spawn']
                   and {item: row['exact_ticks'] for item, row in prior['items'].items()}
                   == {item: row['exact_ticks'] for item, row in stock_profile['items'].items()},
                   'Older economy opening controls require matching measured stock-spawn clocks')
        expected_client = prior['client_sha256']
    io.require(evidence['schema'] == 'economy-knife-opening-native-comparison.2000948.v1' and
               build['trace'] == trace_ref and
               not evidence['promoted'] and build['original_events_unchanged'] and
               not build['body_recipes_changed'] and not build['models_changed'] and
               matches_calibration_assets(pickup['resource_bank']['environment'], bank, asset_binding) and
               stock_profile['first_evaluated_tick_after_spawn'] == 1,
               'Opening evidence must bind the installed assets and stock spawn clock')
    base = checked_run(evidence['runs']['base'], 'base', build, trace_ref)
    rebuilt = checked_run(evidence['runs']['output'], 'output', build, trace_ref)
    io.require(base['runtime'] == rebuilt['runtime'] and
               base['modules']['client.dll']['sha256'] == rebuilt['modules']['client.dll']['sha256'] ==
               expected_client, 'Opening controls must bind their verified recording client')
    expected = trace['expected_native']
    observations = evidence['observations']
    items = {row['hold']['item'] for row in trace['opening']}
    io.require(len(items) == 5 and items.isdisjoint(int(item) for item in stock_profile['items']) and
               Counter((row['item'],row['phase']) for row in expected) ==
               {(item,phase):1 for item in items for phase in ('draw','idle')} and
               [row['expected'] for row in observations] == expected and
               all([row['actual_paused_console_label'] for row in run['samples']] ==
                   [row['tick'] for row in expected] for run in (base,rebuilt)),
               'One draw and one idle for each measured economy model required')
    for row in observations:
        result = row['output']
        io.require(result['native_item'] == row['expected']['item'] and result['identity_exact'] and
                   result['clock_exact'] and result['visible'] and
                   result['hud_weapon'] == result['held_model'] and
                   (row['expected']['phase'] != 'draw' or not row['base']['visible']),
                   'Every restored model must match its original item, held clock and HUD weapon')
    trials = pickup['results']
    io.require(Counter(row['window']['trial']['item'] for row in trials) == {item:2 for item in items|{42}} and
               all(row['unarmed_before_equip'] and row['best_offsets'] == [1] and
                   row['deploy_stamp_matches_server_tick'] and row['equip_packet_retains_previous_vector']
                   for row in trials), 'Measured acquisition clock required for each economy model')
    return ref, items

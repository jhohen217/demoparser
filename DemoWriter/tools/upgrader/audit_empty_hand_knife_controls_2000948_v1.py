"""Compare stock and economy draw clocks at their first unarmed-to-held publication."""

import argparse
from collections import defaultdict
from contextlib import closing
import csv
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import f32
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import event_projection, scalar, serializer_paths
from .external_cs2_upgrader_v1 import source_weapon_events
from .installed_item_models_v1 import item_models
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .recorded_server_ticks_v1 import recorded_server_ticks
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups


PAWN_FIELDS = ('m_hActiveWeapon', 'm_iHealth', 'm_lifeState')
WEAPON_FIELDS = ('m_iItemDefinitionIndex', 'm_nDeployTick', 'm_hOwnerEntity', 'm_hParent',
    'm_nSubclassID', 'm_hModel', 'm_iWeaponGameplayAnimState', 'm_flWeaponGameplayAnimStateTimestamp')
STATE = 'm_iWeaponGameplayAnimState'
TIMESTAMP = 'm_flWeaponGameplayAnimStateTimestamp'
LIMIT = 64
SCORED = 86


def bind_windows(out, source, tools, trials, events, lives):
    path = out/'held-weapon-timeline.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'weapon-timeline', source, '--output', str(path)],
                   check=True, capture_output=True, timeout=45)
    first_holds = {}
    with path.open(encoding='utf8', newline='') as stream:
        for row in csv.DictReader(stream):
            if row['resolution'] == 'exact_handle':
                key = int(row['pawn_entity']), int(row['handle'])
                first_holds.setdefault(key, int(row['tick']))
    retire(path, out)
    by_handle = defaultdict(list)
    for row in lives:
        if row['class_name'] == 'CKnife':
            by_handle[row['entity'] | row['serial'] << 14].append(row)
    windows = []
    for trial in trials:
        pawn = trial['player']['pawn_wire_handle']
        handle = trial['handle']
        first = first_holds[pawn & 16383, handle]
        creation, = [e for e in by_handle[handle] if e['kind'] == 'create' and not e['checkpoint']]
        io.require(creation['tick'] <= first, 'Exact newly created knife must precede its active publication')
        equips = [e for e in events if e['tick'] == first and e['name'] == 'item_equip' and
                  e['keys'].get('item') == 'knife']
        if len(equips) == 1:
            uid = equips[0]['keys']['userid']
            pickups = [e['keys']['defindex'] for e in events if e['tick'] == first and
                       e['name'] == 'item_pickup' and e['keys']['userid'] == uid]
        else:
            pickups = []
        spawns = [e['tick'] for e in events if e['tick'] <= first and e['name'] == 'player_spawn' and
                  event_projection(e['keys']['userid_pawn'])['index15'] == pawn & 16383 and
                  event_projection(e['keys']['userid_pawn'])['serial_low10'] == (pawn >> 14) & 1023]
        windows.append(dict(trial=trial, first=first, last=first + SCORED + 1, pawn=pawn, handle=handle,
                            created_at=creation['tick'], equip_events=len(equips),
                            equip_packet_pickups=pickups, spawn_ticks=spawns))
    io.require(all(b['first'] - 2 > a['last'] for a,b in zip(windows, windows[1:])),
               'Sufficient distinct first-evaluation observation spans required')
    return windows


def resident_rows(out, source, windows, classes, schema_reader, resident_reader, timing):
    pc, wc = classes['CCSPlayerPawn'], classes['CKnife']
    pawn_fields = serializer_paths(schema_reader, source, 'CCSPlayerPawn', PAWN_FIELDS)
    weapon_fields = serializer_paths(schema_reader, source, 'CKnife', WEAPON_FIELDS)
    io.require(set(pawn_fields) == set(PAWN_FIELDS) and set(weapon_fields) == set(WEAPON_FIELDS),
               'Complete current knife and pawn serializer fields required')
    pawn_map = {tuple(v): k for k,v in pawn_fields.items()}
    weapon_map = {tuple(v): k for k,v in weapon_fields.items()}
    rows = {}
    queries = []
    for w in windows:
        for tick in range(w['first'] - 2, w['last'] + 1):
            rows[tick] = dict(pawn={}, weapon={}, vector={})
            queries.append(dict(tick=tick, entity_id=w['pawn'] & 16383, serial=w['pawn'] >> 14,
                class_id=pc, field_paths=list(pawn_fields.values())+[timing]+[timing+[i] for i in range(LIMIT)]))
            if tick >= w['first']:
                queries.append(dict(tick=tick, entity_id=w['handle'] & 16383, serial=w['handle'] >> 14,
                    class_id=wc, field_paths=list(weapon_fields.values())))
    path = out/'queries.jsonl'
    with path.open('x',encoding='utf8') as stream:
        write_query_groups(stream, queries)
    with closing(run([resident_reader,source,str(path)],out/'audit.log',decode=read_json_lines)) as feed:
        for field in feed:
            row = rows[field['tick']]
            key = tuple(field['field_path'])
            raw = field['value']
            value = None if raw == '<absent/default>' else scalar(raw)
            if field['class_id'] == wc:
                target, name = row['weapon'], weapon_map[key]
            elif key in pawn_map:
                target, name = row['pawn'], pawn_map[key]
            elif key == tuple(timing):
                target, name = row, 'length'
            else:
                io.require(key[:-1] == tuple(timing), 'Unexpected vector subfield')
                target, name = row['vector'], key[-1]
            io.require(name not in target or target[name] == value, 'Inconsistent resident field state')
            target[name] = value
    for row in rows.values():
        length = row['length'] or 0
        vector = row.pop('vector')
        io.require(0 <= length <= LIMIT and set(vector) == set(range(LIMIT)), 'Complete bounded timing vector required')
        row['hex'] = bytes(vector[i] for i in range(length)).hex()
        io.require(all(v is None for i,v in vector.items() if i >= length), 'Vector extends past its declared length')
    retire(path, out)
    return rows


def compare(rows, window, server, bank, pc, weapon):
    first, last, pawn, handle = (window[k] for k in ('first', 'last', 'pawn', 'handle'))
    io.require(all(t in server and server[t] == server[first] + t - first for t in range(first-2, last+1)),
               'Dense native server clock required around the equip edge')
    previous = [rows[t] for t in range(first-2, first)]
    for value in previous:
        io.require(value['pawn']['m_lifeState'] == 0 and value['pawn']['m_iHealth'] > 0,
                   'Live predecessor required')
    unarmed = all(a['pawn']['m_hActiveWeapon'] in (0xffffff,0xffffffff) for a in previous)
    prior_vector_absent = all(not a['hex'] for a in previous)
    transitions = []
    latest = None
    for t in range(first,last+1):
        row = rows[t]
        w, p = row['weapon'], row['pawn']
        io.require(p['m_hActiveWeapon'] == handle and p['m_lifeState'] == 0 and p['m_iHealth'] > 0 and
                   pawn in (w['m_hOwnerEntity'], w['m_hParent']), 'Exact uninterrupted held knife required')
        pair = w[STATE], w[TIMESTAMP]
        if pair != latest:
            transitions.append(dict(tick=t, server_tick=server[t], state=pair[0], timestamp=pair[1]))
            latest = pair
    attempts = []
    identity = pawn & 16383, pc, pawn >> 14
    for offset in (-2, -1, 0, 1, 2):
        start = first + offset
        sequence = SourceWeaponTimingSequence(bank,pawn_index=identity[0],class_id=pc,serial=identity[2],
            interval=1/64,action_scale=1,empty_overlay_tracks=True)
        exact = 0
        state_exact = 0
        differences = []
        for t in range(start,last+1):
            built = sequence.advance(tick=t,identity=identity,weapon_handle=handle,weapon=weapon,
                ammo=None,seed='draw' if t==start else None,server_tick=server[t])
            if t < first+2:
                continue
            actual = rows[t]
            payload = built['payload'].hex()
            same = payload == actual['hex']
            same_state = built['gameplay_state'] == actual['weapon'][STATE]
            exact += same
            state_exact += same_state
            if (not same or not same_state) and len(differences) < 2:
                differences.append(dict(tick=t,predicted=payload,native=actual['hex']))
        attempts.append(dict(seed_offset=offset, vector_matches=exact, state_matches=state_exact,
                             first_differences=differences))
    matches = [r['seed_offset'] for r in attempts if r['vector_matches'] == r['state_matches'] == SCORED]
    first_weapon = rows[first]['weapon']
    return dict(window=window, unarmed_before_equip=unarmed, predecessor_vector_absent=prior_vector_absent,
        equip_packet_retains_previous_vector=rows[first]['hex'] == previous[-1]['hex'],
        first_predecessors=[dict(active=r['pawn']['m_hActiveWeapon'],vector=r['hex']) for r in previous],
        first_server_tick=server[first], native_item=first_weapon['m_iItemDefinitionIndex'],
        native_subclass=first_weapon['m_nSubclassID'], native_model_handle=first_weapon['m_hModel'],
        first_deploy_tick=first_weapon['m_nDeployTick'], deploy_stamp_matches_server_tick=
        first_weapon[TIMESTAMP] == f32(server[first]/64), transitions=transitions,
        first_vectors=[dict(tick=t,hex=rows[t]['hex'],state=rows[t]['weapon'][STATE]) for t in range(first,first+4)],
        compared=SCORED, best_offsets=matches, offsets=attempts)


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for k in ('capture','resource-bank','out'):
        parser.add_argument('--'+k,type=Path,required=True)
    a = parser.parse_args()
    fresh_directory(a.out)
    cap_ref, cap = document(a.capture)
    source = cap['recorded_demo']
    trials = cap['empty_hand_knife_controls']
    io.require(cap['state'] == 'observations_collected' and cap['owned_process_closed'] and
               cap['process_exit_code'] == cap['frames_saved'] == 0 and cap['sources_unchanged'] and
               all(t['native_model'] == t['expected_model'] for t in trials) and pin_demo(source['path']) == source,
               'Closed exact native acquisition control required')
    tools = Toolset()
    current, labels = class_and_packet_index(source['path'])
    pc, timing = timing_field(source['path'])
    io.require(pc == current['CCSPlayerPawn'], 'Exact native pawn serializer required')
    server = recorded_server_ticks(source['path'])
    events = source_weapon_events.read_events(Path(source['path']))
    life = json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')), source['path']],timeout=90))
    catalog = item_models(sorted({t['item'] for t in trials}))
    names = {r['item_def_index']: r['name'] for r in catalog['items']}
    _, bank_index = document(a.resource_bank/'bank.json')
    env = bank_index['environment']
    bank = ResourceBank(a.resource_bank,exporter=env['exporter']['path'],
                        vrf_library=Path(env['libraries'][0]['path']).parent)
    from .upgrade_weapon_timing_v1 import TIMING_TOOLS, TOOL_ROOT
    pins = {k: io.pin(TOOL_ROOT/TIMING_TOOLS[k][0]) for k in ('schema-reader','resident-auditor')}
    io.require(all(p['sha256'] == TIMING_TOOLS[k][1] for k,p in pins.items()), 'Exact current audit tools required')
    a.out.mkdir()
    windows = bind_windows(a.out,source['path'],tools,trials,events,life)
    io.require(all(set(range(w['first']-2,w['last']+1))<=set(labels) for w in windows), 'Exact packet windows required')
    rows = resident_rows(a.out,source['path'],windows,current,pins['schema-reader']['path'],
                        pins['resident-auditor']['path'],timing)
    proof = [compare(rows,w,server,bank,pc,names[w['trial']['item']]) for w in windows]
    tools.check_unchanged()
    io.require(pin_demo(source['path']) == source, 'Native source changed')
    print(dump(a.out/'proof.json', dict(schema='empty-hand-knife-native-clocks.2000948.v1',producer=io.pin(__file__),
        capture=cap_ref,source=source,tools=pins,resource_bank=bank.receipt(),results=proof,
        economy_spawn_qualified=False,frames_saved=0)))
    for p in proof:
        print(json.dumps(dict(item=p['window']['trial']['item'],repeat=p['window']['trial']['repeat'],
            unarmed=p['unarmed_before_equip'],empty_vector=p['predecessor_vector_absent'],
            native_item=p['native_item'],seed_offsets=p['best_offsets'],
            deploy_tick=p['first_deploy_tick']-p['first_server_tick'],deploy_stamp_exact=p['deploy_stamp_matches_server_tick'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

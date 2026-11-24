"""Apply source-bound stock T draw/inspect intervals to the r22 recorded timeline."""
from collections import defaultdict
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import f32, pack_tree
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, pin, require
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .derive_agent_control_v2 import envelope
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import scalar, serializer_paths
from .knife_inspect_clock_v1 import KnifeInspectClock
from .network_anim_timing_v1 import decode
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .viewmodel_timing_sequence_v1 import compose_switch


OPENING = SCRATCH / 'r22-opening-inspect-builder-2000948-v1'
SOURCE = SCRATCH / 'r22-predicted-draw-clock-prehistory-2000948-v1'
OUT = SCRATCH / 'r22-draw-inspect-builder-2000948-v1'
STATE = 'm_iWeaponGameplayAnimState'
STAMP = 'm_flWeaponGameplayAnimStateTimestamp'
ATTACKS = {'primary_miss': 501, 'secondary_miss': 503}


def choose_episodes(plan, last_label):
    """Keep the first source press per stock draw and admit the measured exits."""
    episodes, pending = [], []
    seen = {}
    for row in plan:
        if row['item'] != 59:
            continue
        key = row['pawn'], row['held'], row['equip']
        if key in seen:
            first = seen[key]
            require(row['press'] - first['press'] < 40
                    and row['next_observed_boundary'] == first['next_observed_boundary'],
                    'Repeated inspect differs from the tested repeated-press shape')
            first['repeat_presses'].append(row['press'])
            continue
        stop = row['next_observed_boundary']
        require(row['press'] < row['release'] < stop and 1 <= row['age'] <= 42,
                'Exact source stock draw, press and release required')
        mode = row['boundary_kind']
        current = dict(row, repeat_presses=[])
        seen[key] = current
        if mode == 'end_or_lifecycle':
            require(stop == last_label + 1 and row['held_until'] == last_label,
                    'Source lifetime boundary needs its own native exit control')
        else:
            require(row['dense_original_net_ticks'], 'Dense original packet clock required over an inspect lifetime')
            require(mode in ATTACKS or mode == 'weapon_switch' and row['incoming_item'] in (9, 43),
                    'Stock knife exit has a different action or incoming weapon')
        if stop - row['press'] >= 320:
            pending.append(current)
        else:
            episodes.append(current)
    return episodes, pending


def incoming_branch(payload, outgoing_key):
    root = decode(payload)['root']
    children = root['children']
    require(len(children) == 2 and children[0]['key'] == outgoing_key and children[1]['key'] != outgoing_key,
            'Expected distinct outgoing and incoming weapon branches')
    root['children'] = [children[1]]
    return pack_tree(root)


def generate(episode, rows, bank):
    start = episode['press']
    stop = episode['next_observed_boundary']
    mode = episode['boundary_kind']
    knife = episode['held']
    require(rows[start-1]['state'] == 11 and rows[start-1]['handle'] == knife,
            'The unmodified predecessor must be the same stock draw')
    clock = KnifeInspectClock(bank, first_tick=start, prior_phase='draw', interval=1/64)
    stamp = f32(episode['press_server_tick'] / 64)
    for tick in range(start, stop):
        source = rows[tick]
        require(source['handle'] == knife and source['state'] in (11, 50) and not source['checkpoint'],
                f'Exact same held stock knife required at {tick}')
        yield tick, clock.advance(tick), knife, 1000, stamp, knife
    if mode == 'end_or_lifecycle':
        return
    boundary, rejoin = rows[stop], rows[stop+1]
    require(not boundary['checkpoint'] and not rejoin['checkpoint'], 'Exact ordinary exit and rejoin required')
    data = bytes.fromhex(boundary['hex'])
    if mode == 'weapon_switch':
        require(boundary['handle'] == rejoin['handle'] == episode['incoming_handle'] and
                boundary['outgoing_handle'] == knife and boundary['outgoing_state'] == 10 and boundary['state'] == 11,
                'Source switch must keep the exact retiring knife and set incoming draw')
        incoming = incoming_branch(data, clock.profile['weapon_key'])
        payload = compose_switch(incoming, clock.advance(stop))
        state = 10
        stamp = f32((episode['press_server_tick'] + stop - start) / 64)
    else:
        require(boundary['handle'] == rejoin['handle'] == knife and boundary['state'] == ATTACKS[mode],
                'Exact existing primary or secondary miss required')
        payload = clock.cancel_into_attack(stop, data)
        state, stamp = boundary['state'], boundary['timestamp']
    yield stop, payload, knife, state, stamp, boundary['handle']
    state_subject = None if mode == 'weapon_switch' else knife
    yield stop+1, bytes.fromhex(rejoin['hex']), state_subject, rejoin['state'], rejoin['timestamp'], rejoin['handle']


def main():
    fresh_directory(OUT)
    opening_ref, opening = document(OPENING/'build.json')
    original_plan_ref, original_plan = document(SOURCE/'opening-knife-plan.json')
    plan_ref, plan = document(SCRATCH/'r22-draw-inspect-episodes-2000948-v1.json')
    proof_ref, proof = document(SCRATCH/'stock-t-draw-inspect-2000948-v1/compiled-draw-inspect-proof.json')
    trace_ref, trace = document(original_plan['timing_trace']['path'])
    parent, source = opening['output'], opening['source']
    require(source == plan['source'] == trace['source'] == pin_demo(source['path']) and
            parent == pin_demo(parent['path']) and trace_ref == original_plan['timing_trace'] and
            sum(r['incoming_exact'] for r in proof['compiled_exits']) == 124,
            'Exact original, opening-inspect parent and verified stock controls required')
    episodes, pending = choose_episodes(plan['rows'], original_plan['source_last_packet_label'])
    require(len(episodes) == 9 and len(pending) == 1 and pending[0]['press'] == 1567,
            'Expected nine supported original held lifetimes and the known natural-outro gap')
    _, timing_root = document(original_plan['timing']['path'])
    _, timing = document(timing_root['timing']['path'])
    writer, reader = timing['writer'], timing['schema_reader']
    require(all(pin(x['path']) == x for x in (writer, reader)), 'Exact reviewed patch and schema tools required')
    classes, labels = class_and_packet_index(parent['path'])
    pc, vector = timing_field(parent['path'])
    require(pc == classes['CCSPlayerPawn'], 'Current pawn vector field required')
    wc = classes['CKnife']
    paths = serializer_paths(reader['path'], parent['path'], 'CKnife', [STATE, STAMP, 'm_hOwnerEntity'])
    active = serializer_paths(reader['path'], parent['path'], 'CCSPlayerPawn', ['m_hActiveWeapon'])['m_hActiveWeapon']
    resource = proof['resources']
    env = resource['environment']
    bank = ResourceBank(Path(resource['manifest']['path']).parents[1], exporter=env['exporter']['path'],
                        vrf_library=Path(env['libraries'][0]['path']).parent)
    actors = {}
    for entry in trace['actors']:
        ref, actor = document(entry['trace']['path'])
        require(ref == entry['trace'], 'Original actor timing trace changed')
        actors[actor['actor']['pawn_wire']] = {r['tick']: r for r in actor['recipes']}

    writes, expect, needs, widths = [], {}, defaultdict(set), {}
    selected = []

    def field(t, h, cls, p, kind, v, *, write):
        identity = t, h&16383, cls, h>>14
        path = tuple(p)
        key = *identity, path
        require(key not in expect, f'Duplicate inspect field at {key}')
        needs[identity].add(path)
        expect[key] = v
        if write:
            writes.append(dict(tick=t, entity_index=h&16383, class_id=cls, serial=h>>14,
                               field_path=p, value=dict(type=kind, value=v)))

    for episode in episodes:
        pawn, knife = episode['pawn'], episode['held']
        rows = actors[pawn]
        generated = list(generate(episode, rows, bank))
        begin, end = generated[0][0], generated[-1][0]
        require(set(range(begin-1, end+1)) <= set(labels), 'Inspect writes require ordinary source labels')
        inspect_count = sum(r[3] == 1000 for r in generated)
        selected.append(dict(pawn=pawn, begin=begin, end=end, inspect_count=inspect_count,
                             end_mode=episode['boundary_kind'], repeated=episode['repeat_presses']))
        field(begin-1, pawn, pc, active, 'u32', knife, write=False)
        field(begin-1, knife, wc, paths[STATE], 'u32', 11, write=False)
        for t, blob, subject, state, stamp, held in generated:
            field(t, pawn, pc, vector, 'u32', len(blob), write=True)
            for i,b in enumerate(blob):
                field(t, pawn, pc, [*vector, i], 'u32', b, write=True)
            field(t, pawn, pc, active, 'u32', held, write=False)
            widths[pawn, t] = len(blob)
            if subject is not None:
                field(t, subject, wc, paths[STATE], 'u32', state, write=True)
                field(t, subject, wc, paths[STAMP], 'f32', f32(stamp), write=True)
                field(t, subject, wc, paths['m_hOwnerEntity'], 'u32', pawn, write=False)

    require(sum(r['inspect_count'] for r in selected) == 940, 'Expected exact nine-interval inspect coverage')
    max_width = max(widths.values())
    for (pawn, t), width in widths.items():
        for i in range(width, max_width+1):
            field(t, pawn, pc, [*vector, i], 'u32', '<absent/default>', write=False)

    OUT.mkdir()
    schedule = dump(OUT/'schedule.json', dict(writes=writes))
    output = OUT/'candidate.dem'
    done = subprocess.run([writer['path'], '--replace-existing-delta-writes', parent['path'], schedule['path'], str(output)],
                          capture_output=True, text=True, encoding='utf8', timeout=180)
    require(done.returncode == 0, f'Exact stock draw-inspect write failed: {done.stdout} {done.stderr}')
    (OUT/'writer.log').write_text(done.stdout, encoding='utf8')
    tools = Toolset()

    def run(name, *args):
        return subprocess.check_output([str(tools.tool(name)), *map(str,args)], encoding='utf8', timeout=180)

    query = dump(OUT/'query.tmp.json', dict(queries=[
        dict(tick=t, entity_id=entity, class_id=cls, serial=serial, field_paths=sorted(fields))
        for (t,entity,cls,serial),fields in sorted(needs.items())]))
    try:
        findings = json.loads(run('audit-entity-fields', output, query['path']))
    finally:
        retire(Path(query['path']), OUT)
    checked = set()
    for r in findings:
        key = r['tick'], r['entity_id'], r['class_id'], r['serial'], tuple(r['field_path'])
        require(key in expect and key not in checked, f'Unexpected resident field {key}')
        expected = expect[key]
        actual = r['value'] if expected == '<absent/default>' else scalar(r['value'])
        if isinstance(expected, float):
            actual = f32(actual)
        require(actual == expected, f'Resident inspect mismatch at {key}: {actual} != {expected}')
        checked.add(key)
    require(checked == expect.keys(), 'Incomplete typed inspect readback')
    touched = {r['tick'] for r in writes}
    changes = envelope(read_demo(parent['path']), read_demo(output), touched)
    events = event_rows(Path(source['path']))
    require(len(events) == 768 and events == event_rows(Path(parent['path'])) == event_rows(output),
            'Original event sequence differs')
    for command in (['verify'], ['roundtrip','--limit','100000000','--include-full-packets']):
        (OUT/(command[0]+'.log')).write_text(run('demo-writer', *command, output), encoding='utf8')
    tools.check_unchanged()
    print(dump(OUT/'build.json', dict(schema='r22-source-built-draw-inspect.v1', producer=pin(__file__),
        original_plan=original_plan_ref, source=source, parent=parent, opening_inspect=opening_ref,
        plan=plan_ref, stock_proof=proof_ref, timing_trace=trace_ref, schedule=schedule,
        output=pin_demo(output), authored=selected, pending=pending, audited_fields=len(checked),
        changed_packets=changes, preserved_events=len(events), conversion_qualified=False, promoted=False)))


if __name__ == '__main__':
    main()

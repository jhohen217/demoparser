"""Transfer measured stock-knife inspect timelines to a checked legacy receiver."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import (
    ABSENT, check_envelope, grouped_audit, query_rows, retire, schedule_row,
)
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import timeline
from .build_r22_draw_inspect_v1 import incoming_branch, STATE, STAMP
from .build_viewmodel_draw_timing_v1 import f32
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, pin_large_file
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import scalar, serializer_paths
from .knife_inspect_clock_v1 import STOCK_CT_KNIFE, STOCK_T_KNIFE
from .knife_inspect_natural_v1 import ReleasedKnifeInspectClock
from .numeric_report_io_v1 import document
from .plan_legacy_stock_inspect_v1 import BRANCH, compile_plan
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .rebind_animation_resource_bank_v1 import rebind
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups
from .timing_signal_deltas_v1 import expand_signals
from .upgrade_weapon_timing_v1 import reviewed_resident_auditor
from .viewmodel_timing_sequence_v1 import compose_switch


def generate(episode, rows, signals, bank):
    start, stop, knife = (episode[k] for k in ('press', 'stop', 'handle'))
    item = episode['item']
    name = STOCK_T_KNIFE if item == 59 else STOCK_CT_KNIFE
    clock = ReleasedKnifeInspectClock(bank, first_tick=start, release_tick=episode['edges'][1]['tick'],
                                      interval=1/64, weapon_index=knife&16383, weapon=name)
    origin = episode['press_server_tick']-start
    for tick in range(start, stop):
        old = rows[tick]
        observed = signals[tick]
        require(observed['handle'] == old['handle'] == knife and observed['pawn']['m_lifeState'] == 0
                and observed['weapon']['m_iItemDefinitionIndex'] == item
                and old['state'] in (11, 50) and not old['checkpoint'],
                f'Original live held stock knife and ordinary source row required at {tick}')
        out = clock.advance(tick, server_tick=origin+tick)
        yield tick, out['payload'], knife, out['gameplay_state'], out['timestamp'], knife, out['phase']
    end, rejoin = rows[stop], rows[stop+1]
    require(not end['checkpoint'] and not rejoin['checkpoint'], 'Ordinary exit and rejoin required')
    if episode['mode'] == 'switch':
        require(end['handle'] == episode['incoming_handle'] == signals[stop]['handle'],
                'Exact original incoming weapon required')
        incoming = incoming_branch(bytes.fromhex(end['hex']), BRANCH[item])
        out = clock.advance(stop, server_tick=origin+stop)
        vector = compose_switch(incoming, out['payload'])
        state, stamp = 10, f32((origin+stop)/64)
        phase, rejoin_subject = out['phase'], None
    else:
        vector = clock.inspect.cancel_into_attack(stop, bytes.fromhex(end['hex']))
        state, stamp, phase, rejoin_subject = end['state'], end['timestamp'], 'attack_cancel', knife
    yield stop, vector, knife, state, stamp, end['handle'], phase
    yield stop+1, bytes.fromhex(rejoin['hex']), rejoin_subject, rejoin['state'], rejoin['timestamp'], rejoin['handle'], 'rejoin'


def source_packets(source, tools, selected_ticks, origin):
    result = subprocess.check_output([str(tools.tool('demo-writer')), 'net-ticks', source['path'],
        '--from', str(min(selected_ticks)), '--to', str(max(selected_ticks))],
        encoding='utf-8', timeout=180).splitlines()
    require(result[0] == 'demo_tick,net_tick', 'Expected source packet clock columns')
    verified = set()
    for line in result[1:]:
        label, server_tick = map(int, line.split(','))
        if label not in selected_ticks:
            continue
        require(label not in verified and server_tick == origin+label,
                f'Original ordinary packet clock differs at {label}')
        verified.add(label)
    require(verified == selected_ticks, 'Missing original ordinary packet clocks')


def verify_fields(out, demo, expected, auditor, mode):
    def by_tick():
        for t in sorted(expected):
            yield from query_rows(t, expected[t])

    request = out/f'{mode}-queries.jsonl'
    with request.open('x', encoding='utf-8') as stream:
        write_query_groups(stream, by_tick())
    counters = Counter()
    try:
        with closing(run([auditor['path'], str(demo), str(request)], out/f'{mode}-audit.log',
                         timeout=600, decode=read_json_lines)) as observed:
            verified = 0
            for tick, (actual_tick, values) in zip(sorted(expected), grouped_audit(observed, counters), strict=True):
                keys = expected[tick]
                require(tick == actual_tick and keys.keys() == values.keys(),
                        f'Incomplete {mode} packet audit at {tick}')
                for k, (kind, want) in keys.items():
                    _, raw = values[k]
                    actual = raw if kind == 'absent' else scalar(raw)
                    if kind == 'f32':
                        actual = f32(actual)
                    require(actual == want, f'{mode} field differs at {tick}: {k}, {actual} vs {want}')
                verified += len(keys)
            return verified
    finally:
        retire(request, out)


def checked_ct(paths):
    if not paths:
        return []
    (standard_ref, standard), (repeat_ref, repeat), (early_ref, early) = [document(p) for p in paths]
    regular = standard['outcomes']
    switches = repeat['outcomes']
    cases = early['cases']
    require(len(regular) == 7 and len(switches) == 4 and repeat['repeat_controls'] == 2 and
            all(r['exact'] == r['compared'] and r['switch_exact'] for r in regular+switches) and
            early['schema'] == 'stock-ct-early-inspect-proof.v1' and len(cases) == 9 and
            {r['age'] for r in cases} >= {2,4,6,7,8,9} and
            {r['exit'] for r in cases} >= {'+attack','+attack2','slot1','slot6'} and
            max(r['exit_age'] for r in cases if r['exit'] == '+attack') == 372 and
            all(r['exact_before'] == r['compared_before'] and r['exact_after'] == r['compared_after'] for r in cases),
            'Exact current stock CT early, repeated, switch, and attack controls required')
    return [standard_ref, repeat_ref, early_ref]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--census', type=Path, required=True)
    parser.add_argument('--regenerated-chain', type=Path, required=True)
    parser.add_argument('--publication', type=Path, required=True)
    parser.add_argument('--native-ak-proof', type=Path, required=True)
    parser.add_argument('--native-stock-t-exits', type=Path, required=True)
    parser.add_argument('--native-stock-ct', type=Path, nargs=3, metavar=('STANDARD','REPEAT','EARLY'))
    parser.add_argument('--rebind-resources', action='store_true',
                        help='Use a new bank manifest after verifying identical animation payloads on the installed build')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    out = fresh_directory(args.out)
    census_ref, census = document(args.census)
    chain_ref, chain = document(args.regenerated_chain)
    publication_ref, publication = document(args.publication)
    native_ref, native = document(args.native_ak_proof)
    exit_ref, exits = document(args.native_stock_t_exits)
    require(native['schema'] == 'stock-t-inspect-ak-clock-proof.v1' and
            {o['outgoing_phase'] for o in native['outcomes']} == {'inspect','inspect_outro','idle','idle_breaker'} and
            len(native['outcomes']) == 6 and all(o['incoming'] == 'weapon_ak47' and o['switch_exact'] and
                o['exact'] == o['compared'] for o in native['outcomes']) and
            sum(r['incoming_exact'] for r in exits['compiled_exits']) == 124,
            'Exact current native stock T switch and attack controls required')
    trace_ref, trace = document(census['trace']['path'])
    signal_ref, signals = document(trace['signals']['path'])
    intent_ref, intents = document(signals['intents']['path'])
    source = trace['source']
    receiver = publication['candidate']
    require(trace_ref == census['trace'] == chain['timing_trace'] and signal_ref == trace['signals']
            and intent_ref == signals['intents'] and signals['interval'] == 1/64 and
            source == census['source'] == chain['source'] == signals['source'] == intents['source'] and
            publication['source']['sha256'] == chain['asset_closure']['output']['sha256'] and
            pin_demo(source['path']) == source and pin_demo(receiver['path']) == receiver,
            'Exact original, timing trace, and current body publication join required')
    ct_proofs = checked_ct(args.native_stock_ct)
    plan, counts = compile_plan(census, trace, signals, intents, early_ct=bool(ct_proofs))
    selected = [r for r in plan if r['pending_reason'] is None]
    require(selected and (ct_proofs or all(r['item'] == 59 for r in selected)),
            'Selected weapon families must have bound native controls in this invocation')
    out.mkdir()
    plan_ref = dump(out/'plan.json',dict(census=census_ref,source=source,receiver=receiver,counts=counts,rows=plan))
    writer, schema = publication['writer'], signals['schema_reader']
    auditor = reviewed_resident_auditor()
    require(all(pin(r['path']) == r for r in (writer,schema,auditor)), 'Reviewed writer and typed readers required')
    classes, ordinary = class_and_packet_index(receiver['path'])
    pc, vector = timing_field(receiver['path'])
    require(classes['CCSPlayerPawn'] == pc, 'Current pawn vector serializer required')
    vec = tuple(vector)
    wc = classes['CKnife']
    fields = serializer_paths(schema['path'],receiver['path'],'CKnife',[STATE,STAMP,'m_hOwnerEntity'])
    state, stamp, owner = (tuple(fields[k]) for k in (STATE,STAMP,'m_hOwnerEntity'))
    active = tuple(serializer_paths(schema['path'],receiver['path'],'CCSPlayerPawn',['m_hActiveWeapon'])['m_hActiveWeapon'])
    resource = native['asset']
    env = resource['environment']
    bank_dir = Path(resource['manifest']['path']).parents[1]
    resource_rebind = None
    if args.rebind_resources:
        bank_dir = out/'current-resource-bank'
        resource_rebind = rebind(resource, bank_dir)
    bank = ResourceBank(bank_dir, exporter=env['exporter']['path'],
                        vrf_library=Path(env['libraries'][0]['path']).parent)
    tools = Toolset()
    labels = {t for e in selected for t in range(e['press']-1,e['stop']+2)}
    require(labels <= set(ordinary), 'Selected labels absent from the converted ordinary receiver')
    source_packets(source,tools,labels,signals['origin'])
    actor_plans = {}
    for e in selected:
        actor_plans.setdefault(e['pawn'],[]).append(e)
    expectations, guards, writes = {}, {}, []
    phases = Counter()
    finishes = []

    def field(target, t, h, cls, path, value, kind='u32', publish=False):
        key = (h&16383,cls,h>>14), path
        frame = target.setdefault(t,{})
        require(key not in frame, f'Duplicate field for exact generation at {t}: {key}')
        frame[key] = kind,value
        if publish:
            writes.append(schedule_row(t,key,(kind,value)))

    for entry in trace['actors']:
        pawn = entry['actor']['pawn_wire']
        if pawn not in actor_plans:
            continue
        intervals = actor_plans[pawn]
        trace_pin, actor = document(entry['trace']['path'])
        original_pin, original = document(actor['source_signals']['path'])
        require(trace_pin == entry['trace'] and original_pin == actor['source_signals'], 'Exact actor inputs required')
        needed = {t for e in intervals for t in range(e['press']-1,e['stop']+2)}
        original_rows = {r['tick']:r for r in expand_signals(original['changes'],signals['observed_ticks'])
                         if r['tick'] in needed}
        rows = {r['tick']:r for r in timeline(actor,sorted(needed))}
        for e in intervals:
            start, stop, knife = (e[k] for k in ('press','stop','handle'))
            for t in (start-1,stop,stop+1):
                old = rows[t]
                field(guards,t,pawn,pc,active,old['handle'])
                old_vector = bytes.fromhex(old['hex'])
                field(guards,t,pawn,pc,vec,len(old_vector))
                for i,b in enumerate(old_vector):
                    field(guards,t,pawn,pc,(*vec,i),b)
            field(guards,start-1,knife,wc,state,11)
            for t,blob,subject,current,time,held,phase in generate(e, rows, original_rows, bank):
                field(expectations,t,pawn,pc,active,held)
                field(expectations,t,pawn,pc,vec,len(blob),publish=True)
                for i,b in enumerate(blob):
                    field(expectations,t,pawn,pc,(*vec,i),b,publish=True)
                for i in range(len(blob),max(len(blob)+1,len(bytes.fromhex(rows[t]['hex'])))):
                    field(expectations,t,pawn,pc,(*vec,i),ABSENT,'absent')
                if subject is not None:
                    field(expectations,t,subject,wc,owner,pawn)
                    field(expectations,t,subject,wc,state,current,publish=True)
                    field(expectations,t,subject,wc,stamp,time,'f32',publish=True)
                phases[phase] += 1
                if t == stop:
                    finishes.append(dict(pawn=pawn,press=start,stop=stop,phase=phase,mode=e['mode']))
    print(f'Applying {len(selected)} source lifetimes with {len(writes):,} timing writes',flush=True)
    base_fields = verify_fields(out,receiver['path'],guards,auditor,'receiver')
    schedule_path = out/'schedule.json'
    with schedule_path.open('x',encoding='utf-8') as stream:
        json.dump(dict(writes=writes),stream,separators=(',',':'),allow_nan=False)
    schedule = pin_large_file(schedule_path,256*1024**2)
    output = out/'candidate.dem'
    completed = subprocess.run([writer['path'],'--replace-existing-delta-writes',receiver['path'],schedule['path'],
        str(output)], capture_output=True, text=True, timeout=600)
    require(completed.returncode == 0, 'Exact ordinary writer failed: '+completed.stderr[-3500:])
    (out/'writer.log').write_text(completed.stdout, encoding='utf-8')
    written_fields = verify_fields(out,output,expectations,auditor,'output')
    changed = {r['tick'] for r in writes}
    frames_changed, frames = check_envelope(receiver['path'],output,min(changed),ordinary_ticks=changed)
    require(frames_changed > 0, 'Build did not change any authored packets')
    events = event_rows(Path(source['path']))
    require(len(events) == publication['events_exact'] and events == event_rows(Path(receiver['path']))
            == event_rows(output), 'Original event sequence changed')
    for command in (['verify'],['roundtrip','--limit','100000000','--include-full-packets']):
        log = subprocess.check_output([str(tools.tool('demo-writer')),*command,str(output)],encoding='utf-8',timeout=600)
        (out/(command[0]+'.log')).write_text(log,encoding='utf-8')
    tools.check_unchanged()
    if resource_rebind is not None:
        bank.check_unchanged()
        require(pin(bank.manifest_path) == resource_rebind['manifest'],
                'Stock inspect must use only the verified rebound animation payloads')
    result = dict(schema='legacy-stock-inspect-build.v1',producer=pin(__file__),plan=plan_ref,source=source,
        receiver=receiver,output=pin_demo(output),publication=publication_ref,chain=chain_ref,
        native_proofs=[native_ref,exit_ref,*ct_proofs],timing_trace=trace_ref,writer=writer,reader=auditor,
        changes=frames_changed,frames=frames,source_net_ticks=len(labels),base_fields=base_fields,
        output_fields=written_fields,events=len(events),phases=dict(phases),selected=len(selected),
        pending=len(plan)-len(selected),finishes=finishes,schedule=schedule,schedule_retired=True,
        frames_saved=0,native_qualified=False,conversion_qualified=False,promoted=False)
    retire(Path(schedule['path']),out)
    if resource_rebind is not None:
        result['resource_rebind'] = resource_rebind
    print(dump(out/'build.json',result))


if __name__ == '__main__':
    main()

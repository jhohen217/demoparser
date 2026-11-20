"""Restore a reviewed native root-Z fade after a source-confirmed airborne crouch."""

import argparse
import json
import math
from pathlib import Path
import struct
import subprocess

from .apply_bounded_timing_timeline_v1 import check_envelope
from .build_phase_carry_window_v1 import changed_frames
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import serializer_paths
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_state_deltas_v1 import expand, verify


ROOT_Z = 'm_flRootBoneOffset_z'
WRITER_SHA = '235200440DF9DA7AF11D17B09263F48F09085AF21BB89AA3A4870DC02EFFE0EF'
MAX_TARGET_ERROR = .025


def scalar_value(typed):
    io.require(typed.startswith('F32(') and typed.endswith(')'), 'Native root-Z field must be a float')
    value = struct.unpack('<f', struct.pack('<f', float(typed[4:-1])))[0]
    io.require(math.isfinite(value), 'Finite native root-Z field required')
    return value


def common_fade(traces):
    io.require(len(traces) >= 2, 'Independent native transitions required')
    reference = traces[0]
    io.require(3 <= len(reference) <= 32 and all(trace == reference for trace in traces)
               and reference[-1] == 0
               and all(left < right <= 0 for left, right in zip(reference, reference[1:])),
               'Native root-Z fade must agree and return monotonically to zero')
    return reference


def read_writes(tool, file, first, last, pawn, root_path):
    text = subprocess.check_output([str(tool), 'fields', '--entity=-1', '--from', str(first), '--to', str(last),
                                    '--raw', file], encoding='utf-8', timeout=180)
    io.require(len(text) < 32*1024**2, 'Bounded physical field window required')
    others, root = [], {}
    tick = None
    for entry in text.splitlines():
        line = entry.strip()
        if line.startswith('tick '):
            tick = int(line.split()[1])
        elif line.startswith('entity ') and ' bits ' in line:
            _, index, tail = line.split(None, 2)
            header, payload = tail.rsplit(' path ', 1)
            path, wire = payload.split(' bits ', 1)
            name, value = header.split(None, 1)
            if int(index) == pawn and name.endswith('.'+ROOT_Z) and json.loads(path) == root_path:
                io.require(tick is not None and tick not in root, 'One root-Z write per selected packet required')
                root[tick] = (value.strip(), wire.strip())
            else:
                others.append((tick, line))
    return others, root


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('motion', 'bank-proof', 'schema-reader', 'writer', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--publication-delay', type=int, choices=(0, 1), default=0,
                        help='Diagnostic shift when current playback shows the old origin arriving one label later')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    motion_ref, motion = io.document(args.motion)
    bank_ref, bank = io.document(args.bank_proof)
    io.require(motion['original'] == bank_ref and len(motion['selected']) >= 2,
               'Motion-selected genuine native recordings and exact r22 bank probe required')
    stock, parent, source = motion['demo'], bank['candidate'], bank['source']
    io.require(all(pin_demo(ref['path']) == ref for ref in (stock, parent, source)), 'A demo input changed')
    stock_ref, stock_run = io.document(motion['recording']['path'])
    io.require(stock_ref == motion['recording'] and stock_run['recorded_demo'] == stock
               and stock_run['owned_process_closed'] and stock_run['recording_kind'] == 'sourcetv',
               'Closed exact native control required')
    schema = io.pin(args.schema_reader)
    writer = io.pin(args.writer)
    io.require(writer['sha256'] == WRITER_SHA, 'Reviewed quantized writer required')
    tools = Toolset()
    reader = tools.tool('demo-writer')
    stock_path = serializer_paths(schema['path'], stock['path'], 'CCSPlayerPawn', (ROOT_Z,))[ROOT_Z]
    target_path = serializer_paths(schema['path'], parent['path'], 'CCSPlayerPawn', (ROOT_Z,))[ROOT_Z]
    samples, codes = [], []
    for tick in motion['selected']:
        selected, = (c for c in motion['cases'] if c['takeoff'] == tick)
        io.require(all(selected['checks'].values()) and selected['crouch_offset'] == 1,
                   'Native publication must follow the source crouch timing')
        _, trace = read_writes(reader, stock['path'], tick, tick+12, stock_run['local_player']['pawn_index'], stock_path)
        io.require(list(trace) == list(range(tick, tick+8)) and scalar_value(trace[tick][0]) == 0,
                   'Expected explicit zero, six current nonzero publications, then restored zero')
        samples.append([scalar_value(trace[t][0]) for t in range(tick+1, tick+8)])
        codes.append([trace[t][1] for t in range(tick+1, tick+8)])
    offsets = common_fade(samples)
    io.require(all(row == codes[0] for row in codes), 'Different native root-Z bits for matched physical cases')
    catalog_ref, catalog = io.document(bank['source_catalog'][0]['path'])
    actor_ref, actor = io.document(bank['source_catalog'][1]['path'])
    io.require([catalog_ref, actor_ref] == bank['source_catalog'] and catalog['source'] == source,
               'Reviewed original source actor required')
    clock = [(row['label'], row['server_tick']) for row in catalog['clock']]
    verify(actor['records'], clock, actor['source_digest'], actor['samples'])
    takeoff = bank['first']
    crouch = takeoff+1
    first = crouch+args.publication_delay
    stop = first+len(offsets)-1
    states = {t:v for t,_,v in expand(actor['records'], clock) if takeoff-1 <= t <= stop+1}
    wire = actor['actor']['pawn_wire']
    pawn = actor['actor']['pawn']
    io.require(list(states) == list(range(takeoff-1,stop+2))
               and all(bool(v['m_fFlags'] & 1) == (t < takeoff) and v['m_iHealth'] > 0 and v['m_lifeState'] == 0
                       and v['m_hActiveWeapon'] == states[takeoff]['m_hActiveWeapon']
                       and v['m_flDuckAmount'] == int(t >= crouch) for t,v in states.items()),
               'Exact source airborne crouch with no second stance or owner change required')
    cls = class_and_packet_index(parent['path'])[0]['CCSPlayerPawn']
    before, old_root = read_writes(reader, parent['path'], first, stop, pawn, target_path)
    io.require(before and not old_root, 'Existing source-authored root-Z writes require separate handling')
    writes = [dict(tick=t, entity_index=pawn, class_id=cls, serial=wire >> 14, field_path=target_path,
                   value=dict(type='quantizedf32', value=dict(value=v, max_abs_error=MAX_TARGET_ERROR if v else 0)))
              for t,v in enumerate(offsets, first)]
    args.out.mkdir()
    schedule, prep, candidate = (args.out/name for name in ('schedule.json', 'encoded.json', 'candidate.dem'))
    schedule.write_text(json.dumps(dict(writes=writes), indent=2)+'\n', encoding='utf-8')
    query = args.out/'root-resident-query.json'
    query.write_text(json.dumps(dict(queries=[dict(tick=t, entity_id=pawn, class_id=cls, serial=wire >> 14,
                                                  field_paths=[target_path])
                                             for t in range(first-1,stop+2)])), encoding='utf-8')

    def resident(demo):
        raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), str(demo), str(query)], timeout=120)
        return {r['tick']:r['value'] for r in json.loads(raw)}

    initial = resident(parent['path'])
    io.require(list(initial) == list(range(first-1,stop+2)) and all(
        v == '<absent/default>' or scalar_value(v) == 0 for v in initial.values()
    ), 'Target root-Z must be zero/default around the entire fade')
    for action, out in (('prepare',prep), ('apply',candidate)):
        receipt = subprocess.run([writer['path'], action, parent['path'], str(schedule), str(out)],
                                 capture_output=True, text=True, timeout=180)
        io.require(receipt.returncode == 0, f'Quantized {action} failed: {receipt.stderr.strip()}')
        result = json.loads(receipt.stdout)
        io.require(result['encoding_report']['source_sha256'] == parent['sha256']
                   and len(result['encoding_report']['encodings']) == len(offsets),
                   'Unexpected quantized encoding coverage')
    after, changed = read_writes(reader, str(candidate), first, stop, pawn, target_path)
    io.require(before == after and list(changed) == list(range(first,stop+1)),
               'Only the verified root-Z fields may be written')
    output = resident(candidate)
    observed = [scalar_value(output[t]) for t in range(first,stop+1)]
    physical = [scalar_value(value) for value,_ in changed.values()]
    common_fade([observed,physical])
    io.require(list(output) == list(initial) and output[first-1] == initial[first-1]
               and all(abs(want-actual) <= MAX_TARGET_ERROR for want,actual in zip(offsets,observed,strict=True))
               and scalar_value(output[stop+1]) == 0, 'Bounded decoded root-Z fade and exact zero restore required')
    check_envelope(parent['path'], candidate, first)
    io.require(changed_frames(parent['path'], candidate) == [(7,t) for t in range(first,stop+1)],
               'No other packets or checkpoints may change')
    events = event_rows(Path(parent['path']))
    io.require(events == event_rows(candidate) == event_rows(Path(source['path'])), 'Original game events must match')
    for cmd, opts in (('verify', []), ('roundtrip',['--limit','100000000','--include-full-packets'])):
        result = subprocess.run([str(reader), cmd, *opts, str(candidate)], check=True, capture_output=True, timeout=360)
        (args.out/(cmd+'.log')).write_bytes(result.stdout+result.stderr)
    tools.check_unchanged()
    report = dict(schema='airborne-crouch-offset-probe.v1', producer=io.pin(__file__), motion=motion_ref,
                  native_stock=stock_ref, branch=bank_ref, parent=parent, source=source, candidate=pin_demo(candidate),
                  tools=tools.receipt(), writer=writer, schema_reader=schema, schedule=io.pin(schedule),
                  encoding=io.pin(prep), resident_query=io.pin(query), source_crouch=crouch,
                  publication_delay=args.publication_delay, first=first, restored=stop,
                  stock_takeoffs=motion['selected'], stock_offsets=offsets, stock_bits=codes[0],
                  target_path=target_path, target_max_error=max(abs(a-b) for a,b in zip(offsets,observed,strict=True)),
                  target_bits=[bits for _,bits in changed.values()], applied=output,
                  changed_frames=list(range(first,stop+1)), other_writes_preserved=len(before),
                  events_preserved=len(events), native_qualified=False)
    result_path = args.out/'result.json'
    with result_path.open('x', encoding='utf-8') as file:
        json.dump(report,file,indent=2,allow_nan=False)
        file.write('\n')
    print(io.pin(result_path))


if __name__ == '__main__':
    main()

"""Observe a source pawn's recipe and graph through continuous CS2 playback."""

import argparse
from collections import Counter
from pathlib import Path
import re
import struct
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, read, resolve
from .capture_readonly_body_resources_2000948_v1 import CONTEXT_PROFILE
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import CHUNKS, OwnedReader


def reader(observer, pawn, handle):
    ref, layout = io.document(CONTEXT_PROFILE)
    io.require(ref['sha256'] == 'EE79B8948339111403272FEEB13853DD4D90CDB8EC23E6C9B81B7B656BE5EACE'
               and observer.modules['client.dll']['sha256'] == layout['client']['sha256'],
               'Exact loaded graph context layout required')
    for witness in layout['witnesses']:
        code = bytes.fromhex(witness['bytes'])
        io.require(read(observer, observer.client + int(witness['rva'], 16), len(code)) == code,
                   'Loaded graph context reader differs')
    fields = dict(algorithm=('m_nAnimationAlgorithm', 'I'),
                  primary_graph=('m_primaryGraphId', 'Q'),
                  slot=('m_nSerializePoseRecipeAG2ActiveSlot', 'I'),
                  version=('m_nSerializePoseRecipeVersionAG2', 'i'),
                  graph_iteration=('m_nServerGraphInstanceIteration', 'i'),
                  context_iteration=('m_nServerSerializationContextIteration', 'i'),
                  network_animation_changed=('m_bNetworkedAnimationInputsChanged', 'B'))
    offsets = {name: (observer.field('CBaseAnimGraphController', field), fmt)
               for name, (field, fmt) in fields.items()}
    body_at = observer.field('C_BaseEntity', 'm_CBodyComponent')
    sim_tick = observer.field('C_BaseEntity', 'm_nSimulationTick')
    predictable = observer.field('C_BaseEntity', 'm_bPredictable')
    graph_at = observer.field('CBaseAnimGraphController', 'm_hGraphDefinitionAG2')
    dynamic = observer.field('CBaseAnimGraphController', 'm_SerializePoseRecipeAG2Dynamic')

    def sample():
        presence = observer.source_generation_presence(pawn, handle)
        if not presence['source_generation_present']:
            return dict(pawn_present=False)
        entity, _ = resolve(observer, pointer(observer, observer.client + CHUNKS),
                            presence['current_native_full_handle'])
        body = number(observer, entity + body_at, 'Q')
        if not body:
            return dict(pawn_present=True, body_present=False)
        controller = body + layout['controller_in_body_component']
        context = controller + layout['context_in_controller']
        count, padding, data, capacity = struct.unpack('<IIQQ', read(observer, controller + dynamic, 24))
        io.require(padding == 0 and count <= 512 and count <= capacity <= 4096,
                   'Bounded AG2 payload vector required')
        payload = read(observer, data, count) if count else b''
        graph_handle = number(observer, controller + graph_at, 'Q')
        binding_word = (number(observer, graph_handle, 'Q')
                        if 0x10000 <= graph_handle <= 0x7fffffffffff and graph_handle % 8 == 0 else None)
        return dict(pawn_present=True, body_present=True, native_entity=entity,
                    graph_handle=graph_handle, graph_binding_word=binding_word,
                    graph_instance=number(observer, controller + layout['graph_instance_value_in_controller'], 'Q'),
                    context_root=number(observer, context, 'Q'),
                    resource_width=number(observer, context + layout['resource_width_in_context'], 'I'),
                    context_validity=number(observer, context + layout['validity_count_in_context'], 'i'),
                    simulation_tick=number(observer, entity + sim_tick, 'i'),
                    predictable=bool(number(observer, entity + predictable, 'B')),
                    payload=payload.hex(), payload_size=count,
                    payload_clock=int.from_bytes(payload[:4], 'little') if count >= 4 else None,
                    **{name: number(observer, controller + off, fmt) for name, (off, fmt) in offsets.items()})
    return sample


def opening(observer, actors, send, receive, report, save):
    (pawn, handle), = actors.items()
    sample = reader(observer, pawn, handle)
    refused = Counter()

    def label():
        return observer.demo_clock()['normalized_tick_readonly_candidate']

    def boundary():
        before = label()
        send('demo_marktick')
        seen = re.findall(r'Marked tick (\d+) in', receive(.45))
        after = label()
        return dict(before=before, after=after, console=[int(t) for t in seen],
                    exact=seen == [str(before)] and before == after)

    report['start_attempts'] = []
    for _ in range(3):
        send('demo_pause')
        receive(.35)
        start = boundary()
        report['start_attempts'].append(start)
        if start['exact']:
            break
    report['paused_start'] = start
    io.require(start['exact'] and 0 <= start['before'] <= 48, 'Startup playhead missed the opening')
    rate = '0.125'
    report['rate_changes'] = [[start['before'], rate]]
    send('demo_timescale ' + rate, 'demo_resume')
    deadline = time.monotonic() + 42
    accepted = set()
    while time.monotonic() < deadline:
        try:
            tick = label()
            if tick >= 470:
                break
            next_rate = '2' if 36 <= tick < 428 else '0.125'
            if next_rate != rate:
                send('demo_timescale ' + next_rate)
                report['rate_changes'].append([tick, next_rate])
                rate = next_rate
            if tick not in accepted and 0 <= tick < 470:
                before = observer.clock()
                first, second = sample(), sample()
                io.require(first == second and label() == tick and observer.clock() == before,
                           'Pawn or sample time changed across the paired read')
                report['rows'].append(dict(label=tick, **first))
                accepted.add(tick)
                if len(accepted) % 32 == 0:
                    save()
        except (ValueError, OSError) as error:
            refused[str(error)] += 1
        time.sleep(.006)
    send('demo_pause')
    receive(.35)
    report['paused_end'] = end = boundary()
    report['refusals'] = dict(refused)
    save()
    io.require(end['exact'] and end['before'] >= 470 and report['rows'],
               'Opening readback did not reach the verified end label')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--demo', type=Path, required=True)
    p.add_argument('--sha256', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--demo-predict', type=int, choices=(0, 1), default=1)
    a = p.parse_args(argv)
    return capture(['--demo', str(a.demo), '--sha256', a.sha256, '--out', str(a.out),
                    '--only-pawn', '152', '--fps-limit', '30'], reader_class=OwnedReader,
                   observer_validator=validate_observer_modes, capture_family='2000948', adapter_source=Path(__file__),
                   adapter_dependencies=[Path(__file__).with_name('capture_readonly_pose_step_2000946_v4.py'),
                                         CONTEXT_PROFILE],
                   console_control=Control(a.demo_predict), continuous_opening_probe=opening)


if __name__ == '__main__':
    raise SystemExit(main())

"""Build and audit source-derived weapon timing for a legacy Nuke conversion."""

import argparse
import json
import mmap
from pathlib import Path
import subprocess
import sys

from . import build_legacy_timing_timeline_pilot_v1 as timeline
from . import build_legacy_timing_trace_v1 as trace_builder
from . import bind_legacy_ssg08_graph_2000948_v1 as ssg08_binding
from .check_native_body_switch_receipt_v1 import checked_body_switch
from .check_native_playback_receipt_v1 import checked_playback
from . import extract_legacy_action_intents_v1 as intents_builder
from . import extract_legacy_timing_signals_v1 as signals_builder
from . import external_cs2_upgrader_v1 as external
from . import source_timing_base_v1 as source_base
from . import reapply_r22_awp_bank_clock_v1 as r22_bank_clock
from . import reapply_r22_awp_crouch_attachment_v1 as r22_crouch_attachment
from . import reapply_r22_awp_crouch_fade_v1 as r22_crouch_fade
from . import reapply_r22_awp_direction_fade_v1 as r22_direction_fade
from . import reapply_r22_awp_jumps_v1 as r22_jumps
from . import reapply_verified_airborne_root_attachment_v1 as airborne_root_attachment
from . import reapply_verified_body_phase_v1 as body_phase
from . import reapply_verified_weapon_switch_v1 as body_switch
from . import source_recoil_tick_repair_v2 as recoil_timestamps
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .timing_asset_binding_v1 import bind_timing_assets, check_binding_unchanged


TOOL_ROOT = io.SCRATCH / 'cargo-network-reader-v1/release'
TIMING_TOOLS = {
    'writer': ('schedule-entity-fields-indexed.exe', 'C69781FA33B293723D55C7651F77386D0537D28B3E1639C78947F45306B47750'),
    'resident-auditor': ('stream-resident-entity-fields.exe', '4A7153A7E555A4D90A04FB102260D1E9245CBB65ECDDA572FF0F28EB6C2663F6'),
    'schema-reader': ('demo-writer.exe', '491EA220D004EE3143D7B46677A659D3FD798C462E8BE87D60A70205076E2C30'),
}
PACKET_ROLE_READER = (io.SCRATCH/'compact-body-vector-writer-2000948-v1/target/release/stream-resident-entity-fields.exe',
                      '3A1BC3C34FB9F779FCA5CDC0F21508B32B211A92B7111457D8347F25A203EBFD')
RECOIL_PACKET_READER = io.SCRATCH / 'pose-baseline-source-build-20261117-v1/target/release/audit-source-packet-fields-v1.exe'
RECOIL_PACKET_READER_SHA = '4068A71936CC71B841A52AA2F213AE6F09B3E39908C9F4E24BE709B0ACCC1B18'


def source_identity(path):
    source = pin_demo(path)
    with path.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        header = next((external.payload(frame) for frame in external.wire.frames(data) if frame[1] & ~64 == 1), b'')
    fields = {number: value for number, _, value, _ in external.wire.fields(header)}
    io.require((fields.get(2), fields.get(5), fields.get(13)) == (14055, b'de_nuke', 10231),
               'Weapon timing requires a protocol 14055, demo header 10231 de_nuke source')
    return source


def reviewed_resident_auditor():
    name, digest = TIMING_TOOLS['resident-auditor']
    legacy = TOOL_ROOT/name
    if legacy.is_file():
        ref = io.pin(legacy)
        if ref['sha256'] == digest:
            return ref
    path, digest = PACKET_ROLE_READER
    ref = io.pin(path)
    io.require(ref['sha256'] == digest, 'Reviewed resident timing auditor required')
    return ref


def retained_resident_auditor(ref, active):
    name, digest = TIMING_TOOLS['resident-auditor']
    return ref == active or (Path(ref['path']), ref['sha256']) in ((TOOL_ROOT/name, digest), PACKET_ROLE_READER)


def checked_trace(path, source, tools):
    trace_ref, trace = io.document(path)
    io.require(trace.get('schema') == 'legacy-built-timing-trace.v1' and trace.get('source') == source
               and trace_builder.trace_producer_matches(trace.get('producer')),
               'A verified timing trace for this exact source is required')
    signal_ref, signals = io.document(trace['signals']['path'], maximum=timeline.SOURCE_TIMING_JSON_LIMIT)
    intents_ref, intents = io.document(signals['intents']['path'], maximum=timeline.SOURCE_TIMING_JSON_LIMIT)
    io.require(signal_ref == trace['signals'] and signals.get('source') == source
               and intents_ref == signals['intents'] and intents.get('source') == source,
               'Source timing dependencies differ')
    io.require(intents['extra_tools'].get('schema_reader') == tools['schema-reader'],
               'The reviewed serializer reader must be bound to the trace')
    actor_handles = [row['actor']['pawn_wire'] for row in trace['actors']]
    signal_handles = {row['actor']['pawn_wire'] for row in signals['actors']}
    io.require(len(actor_handles) == len(signal_handles) and set(actor_handles) == signal_handles,
               'The weapon timing trace must cover the full source roster')
    return trace_ref, signals, bind_timing_assets(trace)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path, help='Original 14055/10231 de_nuke demo')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--base-receipt', type=Path, help='Reuse a checked base for this source')
    parser.add_argument('--exe', type=Path, help='External converter for a fresh base')
    parser.add_argument('--threads', type=int, help='External converter threads for a fresh base')
    parser.add_argument('--timing-trace', type=Path, help='Reuse a checked source timing trace')
    parser.add_argument('--timing-receipt', type=Path,
                        help='Resume from verified timing output with its original base and trace')
    parser.add_argument('--body-composition', type=Path,
                        help='Reapply verified body phase repairs for the same source and conversion base')
    parser.add_argument('--r22-awp-jumps', type=Path, nargs=2, metavar=('BUILD', 'NATIVE'),
                        help='Reapply the two measured r22 AWP body jump repairs')
    parser.add_argument('--r22-awp-bank-clock', type=Path, nargs=2, metavar=('BUILD', 'EXACT'),
                        help='Carry the measured r22 AWP jump phase across the airborne bank change')
    parser.add_argument('--r22-awp-crouch-fade', type=Path, nargs=2, metavar=('BUILD', 'NATIVE'),
                        help='Reapply the measured r22 crouch root offset and standing-to-crouch gait fade')
    parser.add_argument('--r22-awp-direction-fade', type=Path, nargs=2, metavar=('BUILD', 'NATIVE'),
                        help='Reapply the verified r22 directional crouch and release fade')
    parser.add_argument('--r22-awp-crouch-attachment', type=Path, nargs=3, metavar=('BUILD', 'NATIVE', 'FINE'),
                        help='Reapply the r22 crouch weapon offset verified at two frame cadences')
    parser.add_argument('--body-switch-repair', type=Path, nargs=2, metavar=('BUILD', 'NATIVE'),
                        help='Reapply a paired native-tested gait repair for the same source and body recipes')
    parser.add_argument('--airborne-root-attachment-repair', type=Path, nargs=2, metavar=('BUILD', 'NATIVE'),
                        help='Reapply the paired native-tested airborne root fade and weapon correction')
    parser.add_argument('--restore-recoil-timestamps', action='store_true',
                        help='Restore source recoil timestamps and checkpoint state for a full legacy Nuke match')
    parser.add_argument('--verified-body-chain', type=Path,
                        help='Replay a native-tested source body chain on its exact upgraded receiver')
    parser.add_argument('--render-gate-reference', type=Path, metavar='DEMO',
                        help='Restore the source-backed movement render gate after body and weapon composition')
    parser.add_argument('--native-body-switch-evidence', type=Path, nargs='+', metavar='COMPARISON',
                        help='Recompute retained native switch measurements on the final output')
    parser.add_argument('--native-playback-evidence', type=Path, nargs=2, metavar=('RESULT', 'SEEK_PLAN'),
                        help='Verify retained native playback and exact seeks against the final output')
    parser.add_argument('--resource-bank', type=Path, help='Installed animation cache for fresh timing extraction')
    parser.add_argument('--exporter', type=Path, help='GraphJson exporter DLL for fresh timing extraction')
    parser.add_argument('--vrf-library', type=Path, help='Directory containing the VRF DLLs for fresh extraction')
    parser.add_argument('--ssg08-calibration', type=Path, nargs=2, metavar=('MODEL', 'CLOCK'),
                        help='Bind legacy SSG 08 holds using the installed-model and native clock evidence')
    parser.add_argument('--economy-opening-evidence', type=Path, help='Use verified economy model clocks in fresh candidate tracing')
    parser.add_argument('--armored-knife-contact-evidence', type=Path, nargs='+', metavar='PROOF',
                        help='Use native-verified armored heavy-hit clocks in fresh candidate tracing')
    parser.add_argument('--primary-knife-attack-evidence', type=Path, nargs='+', metavar='PROOF',
                        help='Use native-verified primary knife clocks in fresh candidate tracing')
    args = parser.parse_args(argv)
    if args.r22_awp_bank_clock and not args.r22_awp_jumps:
        parser.error('--r22-awp-bank-clock requires --r22-awp-jumps')
    if args.r22_awp_crouch_fade and not args.r22_awp_bank_clock:
        parser.error('--r22-awp-crouch-fade requires --r22-awp-bank-clock')
    if args.r22_awp_direction_fade and not args.r22_awp_crouch_fade:
        parser.error('--r22-awp-direction-fade requires --r22-awp-crouch-fade')
    if args.r22_awp_crouch_attachment and not args.r22_awp_direction_fade:
        parser.error('--r22-awp-crouch-attachment requires --r22-awp-direction-fade')
    if args.native_body_switch_evidence and not args.body_switch_repair:
        parser.error('--native-body-switch-evidence requires --body-switch-repair')
    if args.timing_receipt and (not args.timing_trace or not args.base_receipt):
        parser.error('--timing-receipt requires its --timing-trace and --base-receipt')
    if args.base_receipt and (args.exe is not None or args.threads is not None):
        parser.error('--exe and --threads apply only when building a fresh base')
    trace_assets = (args.resource_bank, args.exporter, args.vrf_library)
    if args.timing_trace and any(trace_assets):
        parser.error('Choose a retained --timing-trace or the three fresh extraction arguments')
    if args.timing_trace and args.ssg08_calibration:
        parser.error('SSG 08 calibration is applied when constructing the trace')
    if args.timing_trace and args.economy_opening_evidence:
        parser.error('Economy opening evidence is applied when constructing the trace')
    if args.timing_trace and args.armored_knife_contact_evidence:
        parser.error('Armored knife evidence is applied when constructing the trace')
    if args.timing_trace and args.primary_knife_attack_evidence:
        parser.error('Primary knife evidence is applied when constructing the trace')
    if not args.timing_trace and not all(trace_assets):
        parser.error('Fresh extraction requires --resource-bank, --exporter, and --vrf-library')
    if args.vrf_library is not None and not all(
            (args.vrf_library / name).is_file() for name in ('ValveResourceFormat.dll', 'ValveKeyValue.dll')):
        parser.error('--vrf-library must be the directory containing ValveResourceFormat.dll and ValveKeyValue.dll')
    if args.threads is not None and not 1 <= args.threads <= 16:
        parser.error('--threads must be between 1 and 16')
    fresh_directory(args.out)
    source = source_identity(args.demo)
    if args.base_receipt:
        base_ref, base_receipt = io.document(args.base_receipt)
    if args.timing_receipt:
        timing_ref, result = io.document(args.timing_receipt)
    source_built = args.base_receipt is not None and base_receipt['schema'] == source_base.SCHEMA
    tools = {name: io.pin(TOOL_ROOT / file) for name, (file, _) in TIMING_TOOLS.items()
             if name != 'resident-auditor' and (name != 'writer' or not source_built)}
    io.require(all(ref['sha256'] == TIMING_TOOLS[name][1] for name, ref in tools.items()),
               'Installed timing tool binaries differ from the reviewed build')
    if source_built:
        if args.timing_receipt:
            recorded_writer = Path(result['writer']['path'])
            io.require(recorded_writer.name == 'schedule-entity-fields-indexed.exe' and
                       io.ordinary_path(recorded_writer, (io.SCRATCH,)) == recorded_writer and
                       io.pin(recorded_writer) == result['writer'], 'Historical timing writer changed')
            tools['writer'] = result['writer']
            if args.restore_recoil_timestamps:
                tools['recoil-writer'] = source_base.build_writer()
        else:
            tools['writer'] = source_base.build_writer()
    tools['resident-auditor'] = reviewed_resident_auditor()
    if args.restore_recoil_timestamps:
        header = external.read_header(args.demo)
        io.require(external.recorded_map(header) == 'de_nuke'
                   and any(kind == 13 and tick == 0
                           for kind, tick, _ in recoil_timestamps.packet_layout(args.demo, {0}).values()),
                   'Recoil timestamp restoration requires a full legacy Nuke match with a tick-zero checkpoint')
        reader = io.pin(RECOIL_PACKET_READER)
        io.require(reader['sha256'] == RECOIL_PACKET_READER_SHA, 'Reviewed recoil packet reader required')
        tools['packet-reader'] = reader
    if args.timing_trace:
        trace_ref, signals, timing_assets = checked_trace(args.timing_trace, source, tools)
    if args.base_receipt:
        io.require(base_receipt.get('source') == source
                   and base_receipt.get('status') == 'OFFLINE_CHECKED_CANDIDATE',
                   'A checked base for this exact source is required')
        if args.timing_trace:
            timeline.external_timing_base(base_receipt, signals)
    args.out.mkdir()
    path = args.out / 'upgrade-receipt.json'
    receipt = dict(schema='weapon-timing-upgrade.v1', source=source, producer=io.pin(__file__),
                   tools=tools, stages={}, status='RUNNING', conversion_qualified=False,
                   native_playback_qualified=False, promoted=False)

    def save():
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(receipt, indent=2, allow_nan=False)+'\n', encoding='utf8')
        temp.replace(path)

    def invoke(stage, handler, options, manifest):
        receipt['stage'] = stage
        receipt['stages'][stage] = dict(producer=io.pin(handler.__code__.co_filename), arguments=options)
        save()
        io.require(handler(options) in (None, 0), stage+' failed')
        ref, record = io.document(manifest, maximum=timeline.SOURCE_TIMING_JSON_LIMIT)
        receipt['stages'][stage]['receipt'] = ref
        save()
        return ref, record

    def tool_args(*names):
        return [part for name in names
                for part in ('--'+name, tools[name]['path'], '--'+name+'-sha256', tools[name]['sha256'])]

    try:
        if not args.base_receipt:
            base_dir = args.out / 'base'
            options = [source['path'], '--out', str(base_dir)]
            if args.exe is not None:
                options.extend(['--exe', str(args.exe)])
            if args.threads is not None:
                options.extend(['--threads', str(args.threads)])
            base_ref, base_receipt = invoke('base', external.main, options, base_dir/'receipt.json')
        receipt['base_receipt'] = base_ref
        if not args.timing_trace:
            intents_dir = args.out / 'source-intents'
            signals_dir = args.out / 'source-signals'
            trace_dir = args.out / 'source-timing'
            _, intents = invoke('source-intents', intents_builder.main,
                                ['--source', source['path'], '--out', str(intents_dir),
                                 *tool_args('resident-auditor', 'schema-reader')], intents_dir/'intents.json')
            invoke('source-signals', signals_builder.main,
                   ['--intents', str(intents_dir/'intents.json'), '--out', str(signals_dir),
                    *tool_args('resident-auditor')], signals_dir/'signals.json')
            trace_args = ['--signals', str(signals_dir/'signals.json'), '--out', str(trace_dir),
                          '--resource-bank', str(args.resource_bank), '--exporter', str(args.exporter),
                          '--vrf-library', str(args.vrf_library)]
            if args.ssg08_calibration and any(
                    hold.get('weapon_generation') and hold['weapon_generation']['class_name'] == ssg08_binding.CLASS_NAME
                    for hold in intents['hold_intervals']):
                model, clock = args.ssg08_calibration
                folder = args.out/'source-ssg08'
                bindings = folder/'bindings.json'
                invoke('source-ssg08', ssg08_binding.main, [
                    '--signals', str(signals_dir/'signals.json'), '--base-build', base_ref['path'],
                    '--model-payload', str(model), '--clock-comparison', str(clock), '--out', str(folder),
                ], bindings)
                trace_args.extend(('--ssg08-bindings', str(bindings)))
            if args.economy_opening_evidence:
                trace_args.extend(('--economy-opening-evidence', str(args.economy_opening_evidence)))
            if args.armored_knife_contact_evidence:
                trace_args.extend(('--armored-knife-contact-evidence', *map(str,args.armored_knife_contact_evidence)))
            if args.primary_knife_attack_evidence:
                trace_args.extend(('--primary-knife-attack-evidence', *map(str,args.primary_knife_attack_evidence)))
            invoke('source-timing', trace_builder.main, trace_args, trace_dir/'trace.json')
            trace_ref, _, timing_assets = checked_trace(trace_dir/'trace.json', source, tools)
        receipt['timing_trace'] = trace_ref
        receipt['timing_assets'] = timing_assets
        timing = args.out / 'timing'
        if args.timing_receipt:
            producer = io.pin(Path(__file__).with_name('apply_bounded_timing_timeline_v1.py'))
            retained = dict(producer, bytes=21032,
                            sha256='6F03269E0125E019EAD5C32E34198AD60C0BF5A5B36F7A639AA1406A336512FC')
            previous = dict(producer, bytes=21906,
                            sha256='697C1183AB0D15F82EBA883F5645F85B3B4C7EF65C1B3B231A2E4A06121D2B63')
            previous_full = dict(producer, bytes=21606,
                                 sha256='AEF45BDDF3FCF46255E27CB99180AED869D38133425F41A814CEB25CC9846A07')
            io.require(result['schema'] == 'source-built-timing-timeline-pilot.v1'
                       and result['producer'] in (producer, retained, previous, previous_full)
                       and result['writer'] == tools['writer'] and result['schema_reader'] == tools['schema-reader']
                       and retained_resident_auditor(result['resident_auditor'], tools['resident-auditor']),
                       'Reviewed timing writer, auditor and schema reader required to resume')
            timing = args.timing_receipt.parent
            receipt['stages']['apply-timing'] = dict(producer=result['producer'], receipt=timing_ref, reused=True)
        else:
            timing_ref, result = invoke('apply-timing', timeline.main, [
                '--trace', trace_ref['path'], '--out', str(timing), '--bounded-schedule',
                '--external-base-receipt', base_ref['path'], *tool_args('writer', 'resident-auditor'),
            ], timing/'pilot.json')
        output = result['output']
        io.require(result['source'] == source and result['base'] == base_receipt['output']
                   and result['external_base_receipt'] == base_ref and result['trace'] == trace_ref
                   and result['original_events_unchanged'] and result['resident_written_fields_verified'] > 0
                   and result['schedule_retired'] and result['temporary_raw_exports_retired']
                   and Path(output['path']) == timing/'pilot.dem' and pin_demo(output['path']) == output,
                   'The applied timing receipt differs from its verified inputs')
        if args.body_composition:
            phase = args.out/'body-phase'
            phase_ref, applied = invoke('body-phase', body_phase.main, [
                '--reference', str(args.body_composition), '--timing', timing_ref['path'], '--out', str(phase),
            ], phase/'receipt.json')
            io.require(applied['timing'] == timing_ref and applied['source'] == source
                       and applied['events_preserved'] == result['original_event_count']
                       and io.pin(phase_ref['path']) == phase_ref, 'Body phase input or events differ')
            receipt['timing_output'] = output
            output = applied['output']
        if args.r22_awp_jumps:
            build, native = args.r22_awp_jumps
            jumps = args.out/'r22-awp-jumps'
            _, applied = invoke('r22-awp-jumps', r22_jumps.main, [
                '--build', str(build), '--native', str(native), '--source', source['path'],
                '--receiver', output['path'], '--out', str(jumps),
            ], jumps/'receipt.json')
            io.require(applied['input'] == output and applied['source'] == source and
                       applied['events_preserved'] == result['original_event_count'],
                       'r22 jump input or events differ')
            output = applied['output']
        if args.r22_awp_bank_clock:
            build, exact = args.r22_awp_bank_clock
            clock = args.out/'r22-awp-bank-clock'
            _, applied = invoke('r22-awp-bank-clock', r22_bank_clock.main, [
                '--build', str(build), '--exact', str(exact), '--source', source['path'],
                '--receiver', output['path'], '--out', str(clock),
            ], clock/'receipt.json')
            io.require(applied['input'] == output and applied['source'] == source and
                       applied['events_preserved'] == result['original_event_count'],
                       'r22 bank-clock input or events differ')
            output = applied['output']
        if args.r22_awp_crouch_fade:
            build, native = args.r22_awp_crouch_fade
            fade = args.out/'r22-awp-crouch-fade'
            _, applied = invoke('r22-awp-crouch-fade', r22_crouch_fade.main, [
                '--build', str(build), '--native', str(native), '--source', source['path'],
                '--receiver', output['path'], '--out', str(fade),
            ], fade/'receipt.json')
            io.require(applied['input'] == output and applied['source'] == source and
                       applied['events_preserved'] == result['original_event_count'],
                       'r22 crouch fade input or events differ')
            output = applied['output']
        if args.r22_awp_direction_fade:
            build, native = args.r22_awp_direction_fade
            fade = args.out/'r22-awp-direction-fade'
            _, applied = invoke('r22-awp-direction-fade', r22_direction_fade.main, [
                '--build', str(build), '--native', str(native), '--source', source['path'],
                '--receiver', output['path'], '--out', str(fade),
            ], fade/'receipt.json')
            io.require(applied['input'] == output and applied['source'] == source and
                       applied['events_preserved'] == result['original_event_count'],
                       'r22 directional fade input or events differ')
            output = applied['output']
        if args.r22_awp_crouch_attachment:
            build, native, fine = args.r22_awp_crouch_attachment
            attachment = args.out/'r22-awp-crouch-attachment'
            _, applied = invoke('r22-awp-crouch-attachment', r22_crouch_attachment.main, [
                '--build', str(build), '--native', str(native), '--fine', str(fine),
                '--source', source['path'], '--receiver', output['path'], '--out', str(attachment),
            ], attachment/'receipt.json')
            io.require(applied['input'] == output and applied['source'] == source and
                       applied['events_preserved'] == result['original_event_count'],
                       'r22 attachment input or events differ')
            output = applied['output']
        if args.body_switch_repair:
            build, native = args.body_switch_repair
            switch = args.out/'body-switch'
            _, switch_application = invoke('body-switch', body_switch.main, [
                '--build', str(build), '--native', str(native), '--source', source['path'],
                '--receiver', output['path'], '--out', str(switch),
            ], switch/'receipt.json')
            io.require(switch_application['input'] == output and switch_application['source'] == source
                       and switch_application['events_preserved'] == result['original_event_count'],
                       'Weapon switch input or events differ')
            output = switch_application['output']
        if args.airborne_root_attachment_repair:
            build, native = args.airborne_root_attachment_repair
            airborne = args.out/'airborne-root-attachment'
            _, applied = invoke('airborne-root-attachment', airborne_root_attachment.main, [
                '--build', str(build), '--native', str(native), '--source', source['path'],
                '--receiver', output['path'], '--out', str(airborne),
            ], airborne/'receipt.json')
            io.require(applied['input'] == output and applied['source'] == source
                       and applied['events_preserved'] == result['original_event_count'],
                       'Airborne root and attachment input or events differ')
            output = applied['output']
        if args.restore_recoil_timestamps:
            recoil = args.out/'recoil-timestamps'
            recoil_writer = tools.get('recoil-writer', tools['writer'])
            _, applied = invoke('recoil-timestamps', recoil_timestamps.main, [
                '--original', source['path'], '--candidate', output['path'], '--out', str(recoil),
                '--writer', recoil_writer['path'], '--writer-sha256', recoil_writer['sha256'], *tool_args('packet-reader'),
            ], recoil/'result.json')
            io.require(applied['parent'] == output and applied['source'] == source
                       and applied['events_preserved'] == result['original_event_count']
                       and applied['structural_and_fullpacket_roundtrip_passed'],
                       'Recoil timestamp input, events or packet checks differ')
            output = applied['output']
        if args.verified_body_chain:
            from . import reapply_verified_body_chain_v1 as body_chain
            body_directory = args.out/'verified-body-chain'
            _, body_application = invoke('verified-body-chain', body_chain.main, [
                '--source', source['path'], '--receiver', output['path'],
                '--plan', str(args.verified_body_chain), '--out', str(body_directory),
            ], body_directory/'receipt.json')
            io.require(body_application['input'] == output and body_application['source'] == source
                       and body_application['events_preserved'] == result['original_event_count'],
                       'Verified body chain inputs or events differ')
            output = body_application['output']
            receipt['body_chain_pose'] = body_application['native_pose']
        if args.render_gate_reference:
            from . import restore_movement_render_gate_v1 as render_gate
            directory = args.out/'movement-render-gate'
            options = [source['path'], '--receiver', output['path'], '--target-reference',
                       str(args.render_gate_reference), '--out', str(directory)]
            receipt['stage'] = 'movement-render-gate'
            stage = dict(producer=io.pin(render_gate.__file__), arguments=options)
            receipt['stages']['movement-render-gate'] = stage
            save()
            stage['receipt'], output = render_gate.build(Path(source['path']), Path(output['path']),
                                                         args.render_gate_reference, directory)
            save()
        receipt['stage'] = 'verify'
        save()
        toolset = Toolset()
        checks = {}
        reader = str(toolset.tool('demo-writer'))
        for name, command in (
            ('structural', [reader, 'verify', output['path']]),
            ('packet_roundtrip', [reader, 'roundtrip', '--limit', '100000000', '--include-full-packets',
                                  output['path']]),
            ('light_probe_binding', [sys.executable, str(Path(__file__).with_name('validate_light_probe_binding_v1.py')),
                                     output['path'], '--sha256', output['sha256']]),
        ):
            run = subprocess.run(command, capture_output=True, timeout=300)
            log = args.out/(name+'.log')
            log.write_bytes(run.stdout + run.stderr)
            checks[name] = dict(command=command, exit_code=run.returncode, log=io.pin(log))
            receipt['verification'] = checks
            save()
            io.require(run.returncode == 0, name+' failed; see '+log.name)
        toolset.check_unchanged()
        check_binding_unchanged(timing_assets)
        io.require(pin_demo(args.demo) == source and io.pin(base_ref['path']) == base_ref
                   and io.pin(trace_ref['path']) == trace_ref and io.pin(timing_ref['path']) == timing_ref
                   and io.pin(tools['writer']['path']) == tools['writer']
                   and pin_demo(output['path']) == output, 'Weapon timing input or output changed')
        if args.native_playback_evidence:
            receipt.update(stage='native-playback', output=output)
            save()
            receipt['native_playback'] = checked_playback(output, *args.native_playback_evidence)
            receipt['native_playback_qualified'] = True
        elif args.verified_body_chain and not args.render_gate_reference:
            receipt['native_playback'] = body_application['native_playback']
            receipt['native_playback_qualified'] = True
        if args.native_body_switch_evidence:
            receipt.update(stage='native-body-switch', output=output)
            save()
            receipt['native_body_switch'] = checked_body_switch(output, switch_application, args.native_body_switch_evidence)
        receipt.update(status='OFFLINE_CHECKED_CANDIDATE', output=output, stage='complete',
                       timing=result['logical_counts'], gap_reasons=result['gap_reasons'],
                       observed_timing_actor_ticks=result['observed_built_actor_ticks'],
                       preserved_events=result['original_event_count'],
                       resident_fields_verified=result['resident_written_fields_verified'])
        save()
    except Exception as error:
        receipt.update(status='FAILED', error=str(error))
        save()
        parser.exit(1, f'Weapon timing failed at {receipt["stage"]}: {error}\n')
    print(json.dumps(dict(receipt=io.pin(path), output=receipt['output'], status=receipt['status'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

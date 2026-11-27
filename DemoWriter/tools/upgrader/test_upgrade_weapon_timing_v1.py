"""Exercise the public timing route without starting a native client."""

import csv
import json
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from bitarray import bitarray
from . import reapply_verified_airborne_root_attachment_v1 as airborne_repair
from . import apply_bounded_timing_timeline_v1 as bounded_timeline
from . import check_native_body_switch_receipt_v1 as body_evidence
from . import check_native_playback_receipt_v1 as playback_evidence
from .check_native_playback_receipt_v1 import check_observations
from . import build_legacy_timing_timeline_pilot_v1 as timeline_pilot
from . import build_legacy_timing_trace_v1 as trace_builder
from . import extract_legacy_action_intents_v1 as intents_builder
from . import extract_legacy_timing_signals_v1 as signals_builder
from . import plan_source_weapon_probes_v1 as probe_planner
from . import reapply_r22_awp_jumps_v1 as r22_jumps
from .timing_signal_deltas_v1 import SignalDeltas
from . import upgrade_weapon_timing_v1 as weapon_timing


ENTRY = Path(__file__).with_name('upgrade_demo.py')


def invoke(*args):
    return subprocess.run([sys.executable, '-B', str(ENTRY), '--weapon-timing', *args],
                          capture_output=True, text=True, timeout=30)


class PublicWeaponTiming(unittest.TestCase):
    def test_public_help(self):
        result = invoke('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        for option in ('--target-reference', '--base-receipt', '--timing-trace', '--timing-receipt', '--body-composition',
                       '--r22-awp-jumps', '--r22-awp-bank-clock', '--r22-awp-crouch-fade', '--r22-awp-direction-fade',
                       '--r22-awp-crouch-attachment',
                       '--body-switch-repair', '--airborne-root-attachment-repair', '--restore-recoil-timestamps',
                       '--native-body-switch-evidence', '--native-playback-evidence',
                       '--resource-bank', '--vrf-library', '--ssg08-calibration',
                       '--economy-opening-evidence', '--armored-knife-contact-evidence',
                       '--primary-knife-attack-evidence'):
            self.assertIn(option, result.stdout)

    def test_conflicting_routes(self):
        for other in ('--external-upgrader', '--weapon-timing', '--dockcase-current-base-2000942'):
            with self.subTest(route=other):
                result = invoke(other, '--help')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Choose exactly one', result.stderr)

    def test_trace_modes_are_exclusive(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--resource-bank', 'animations')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Choose a retained --timing-trace', result.stderr)

    def test_fresh_extraction_requires_all_its_inputs(self):
        result = invoke('old.dem', '--out', 'candidate', '--resource-bank', 'animations')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Fresh extraction requires', result.stderr)

    def test_economy_opening_evidence_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--economy-opening-evidence', 'comparison.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('applied when constructing the trace', result.stderr)

    def test_ssg08_calibration_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--ssg08-calibration', 'model.json', 'clock.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('SSG 08 calibration is applied when constructing the trace', result.stderr)

    def test_armored_contact_evidence_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--armored-knife-contact-evidence', 'bayonet.json', 'push.json', 'canis.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Armored knife evidence is applied when constructing the trace', result.stderr)

    def test_primary_attack_evidence_requires_trace_construction(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--primary-knife-attack-evidence', 'canis.json', 'push.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Primary knife evidence is applied when constructing the trace', result.stderr)

    def test_vrf_argument_requires_the_dll_directory(self):
        result = invoke('old.dem', '--out', 'candidate', '--resource-bank', 'animations',
                        '--exporter', 'GraphJson.dll', '--vrf-library', 'ValveResourceFormat.dll')
        self.assertEqual(result.returncode, 2)
        self.assertIn('must be the directory', result.stderr)

    def test_base_options_cannot_be_ignored(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--base-receipt', 'base.json', '--threads', '4')
        self.assertEqual(result.returncode, 2)
        self.assertIn('apply only when building a fresh base', result.stderr)

    def test_fresh_weapon_timing_cannot_launch_the_external_converter(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json', '--exe', 'comparison.exe')
        self.assertEqual(result.returncode, 2)
        self.assertIn('explicit --external-upgrader comparison route', result.stderr)

    def test_target_reference_cannot_be_ignored_on_resume(self):
        result = invoke('old.dem', '--out', 'candidate', '--base-receipt', 'base.json',
                        '--timing-trace', 'trace.json', '--target-reference', 'target.dem')
        self.assertEqual(result.returncode, 2)
        self.assertIn('only to a fresh source-built base', result.stderr)

    def test_timing_resume_requires_exact_trace_and_base_inputs(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--timing-receipt', 'pilot.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('requires its --timing-trace and --base-receipt', result.stderr)

    def test_native_body_switch_evidence_requires_reapplied_repair(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--native-body-switch-evidence', 'comparison.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--native-body-switch-evidence requires --body-switch-repair', result.stderr)


class NativeBodySwitchEvidence(unittest.TestCase):
    def test_rejects_same_size_demo_with_different_content(self):
        output = dict(path='rebuilt.dem', sha256='rebuilt', bytes=10)
        observed = dict(path='observed.dem', sha256='observed', bytes=10)
        producer = {'sha256': body_evidence.CLIENT_SHA}
        report = dict(schema='reapplied-grounded-weapon-switch-native-comparison.v1',
                      producer=producer, scoring=producer, promoted=False, output=observed)
        with patch.object(body_evidence.io, 'pin', return_value=producer), \
             patch.object(body_evidence, 'document', return_value=({}, report)):
            with self.assertRaisesRegex(ValueError, 'target the final demo bytes'):
                body_evidence.checked_body_switch(output, {'output': output}, [Path('comparison.json')])


class NativeCrouchCohortEvidence(unittest.TestCase):
    def test_rejects_an_unmeasured_crouch_in_a_full_cohort_summary(self):
        build_ref = {'sha256': 'build'}
        report_ref = {'sha256': 'review'}
        variant = {'sha256': 'variant'}
        documents = {
            'scope': {'cases': [{'edge': {'tick': tick}} for tick in range(14)]},
            'original_wire': {},
            'shifted_wire': {},
            'ordinary': dict(build=variant, total=13, passed=13, frames_saved=0,
                             cases=[dict(crouch=tick, passed=True, checks={'root': True}) for tick in range(12)]),
            'phase': dict(results={'early': {'first_rise_label': 13}}),
        }
        paths = {role: {'path': role} for role in documents}
        evidence = dict(paths, schema='reviewed-independent-airborne-crouch-evidence.v1', build=build_ref,
                        passed=14, frames_saved=0, promoted=False, covered_crouches=list(range(14)))
        with patch.dict(airborne_repair.REVIEWED_CASES, {'build': 'review'}), \
             patch.object(airborne_repair, 'document', side_effect=lambda role: (paths[role], documents[role])):
            with self.assertRaisesRegex(ValueError, 'Every independent crouch'):
                airborne_repair.checked_cohort(build_ref, {'variant': variant}, report_ref, evidence)


class R22JumpComposition(unittest.TestCase):
    def test_crouch_attachment_requires_direction_fade(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--r22-awp-crouch-attachment', 'build.json', 'native.json', 'fine.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--r22-awp-crouch-attachment requires --r22-awp-direction-fade', result.stderr)

    def test_direction_fade_requires_crouch_fade(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--r22-awp-direction-fade', 'build.json', 'native.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--r22-awp-direction-fade requires --r22-awp-crouch-fade', result.stderr)

    def test_crouch_fade_requires_bank_clock(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--r22-awp-crouch-fade', 'build.json', 'native.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--r22-awp-crouch-fade requires --r22-awp-bank-clock', result.stderr)

    def test_bank_clock_requires_reapplied_jumps(self):
        result = invoke('old.dem', '--out', 'candidate', '--timing-trace', 'trace.json',
                        '--r22-awp-bank-clock', 'build.json', 'exact.json')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--r22-awp-bank-clock requires --r22-awp-jumps', result.stderr)

    @staticmethod
    def demo(overrides):
        wire = r22_jumps.wire
        frames = []
        for tick in (1, *(t for a, b in r22_jumps.WINDOWS for t in range(a, b+1))):
            data = overrides.get(tick, b'original')
            frames.append(b'\x07'+wire.encvar(tick)+wire.encvar(len(data))+data)
        return b'PBDEMS2\0'+struct.pack('<II', 16+sum(map(len, frames[:-1])), 0)+b''.join(frames)

    def test_preserves_timing_packets_and_adjusts_footer_offset(self):
        prior = self.demo({})
        repaired = self.demo({3956: b'rebuilt jump'})
        receiver = self.demo({1: b'new timing'})
        composed = r22_jumps.recompose(prior, repaired, receiver, {(7, 3956)})
        self.assertEqual(composed, self.demo({1: b'new timing', 3956: b'rebuilt jump'}))

    def test_rejects_timing_change_in_unchanged_part_of_native_window(self):
        prior = self.demo({})
        repaired = self.demo({3956: b'rebuilt jump'})
        receiver = self.demo({4014: b'new timing'})
        with self.assertRaisesRegex(ValueError, 'overlap the measured pose'):
            r22_jumps.recompose(prior, repaired, receiver, {(7, 3956)})


class NativePlaybackEvidence(unittest.TestCase):
    def setUp(self):
        self.output = {'sha256': 'demo-content'}
        self.runtime = {'sha256': 'runtime-content'}
        self.version = 'ClientVersion=2000948\n'
        self.report = dict(
            source_sha256=self.output['sha256'], runtime_sha256=self.runtime['sha256'],
            steam_inf=self.version, exact_seeks=False, seeks_only=False, fatal_lines=[],
            state='completed_observations', natural_end_observed=True, alias='owned.dem',
            owned_process_closed=True, process_exit_code=0, source_unchanged=True,
            runtime_unchanged=True, version_unchanged=True, alias_removed=True,
            owned_shutdown={'quit_sent': True, 'netcon_eof': True},
            frames_saved=0, dll_injection=False, process_memory_writes=0, engine_function_calls=0,
            natural_opening_tick=1, natural_opening_barrier={
                'destination': 1, 'stable_paused_label': True,
                'observations': [{'actual_paused_label': 1}, {'actual_paused_label': 1}],
            },
            natural_traversal_seconds=2.5, natural_effective_timescale=41, natural_timescale=128,
            seeks=[dict(target=tick, acknowledged=True, resumed_observation_seconds=1)
                   for tick in (1, 2000, 1)],
        )
        load = 'SENT: playdemo owned\n'
        self.log = (load + "Marked tick 1 in 'owned.dem'\n" * 2
                    + 'SENT: demo_timescale 128\nSENT: demo_resume\nDemo playback finished (2s)\n'
                    + load + ''.join(
                        f"SENT: demo_goto {tick} 0 1\nDemo Skipping finished at tick {tick}\n"
                        f"Marked tick {tick} in 'owned.dem'\nSENT: demo_timescale 1\nSENT: demo_resume\n"
                        for tick in (1, 2000, 1))
                    + 'SENT: quit\n')

    def check(self):
        check_observations(self.report, [1, 2000, 1], 1, self.output, self.runtime, self.version, self.log)

    def test_accepts_ordered_seeks_including_a_repeated_label(self):
        self.check()

    def test_rejects_changed_demo_content(self):
        self.output['sha256'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'different demo bytes'):
            self.check()

    def test_rejects_stale_executable(self):
        self.runtime['sha256'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'different CS2 executable'):
            self.check()

    def test_rejects_seek_report_missing_a_planned_label(self):
        self.report['seeks'].pop(1)
        with self.assertRaisesRegex(ValueError, 'planned seeks'):
            self.check()

    def test_rejects_seek_with_a_different_native_mark(self):
        self.log = self.log.replace('Marked tick 2000', 'Marked tick 2001')
        with self.assertRaisesRegex(ValueError, 'Seek 2000 lacks its exact mark'):
            self.check()

    def use_stable_seeks(self):
        self.report['seek_mode'] = 'exact-paused-resume.v1'
        for i, row in enumerate(self.report['seeks']):
            tick = row['target']
            fences, replies = [], []
            for n in range(2):
                token = f'EXACT_SEEK_{i*2+n:032x}'
                begin, end = token+'_BEGIN', token+'_END'
                fences.append(dict(actual_paused_label=tick, begin=begin, end=end))
                replies.append(f'SENT: echo {begin}\nSENT: demo_marktick\nSENT: echo {end}\n'
                               f"{begin}\nMarked tick {tick} in 'owned.dem'\n{end}\n")
            row.update(actual_paused_label=tick, stable_paused_label=True,
                       seek_barrier=dict(destination=tick, observations=fences,
                                         stable_paused_label=True, consecutive_exact_readbacks=2))
            self.log = self.log.replace(
                f"Demo Skipping finished at tick {tick}\nMarked tick {tick} in 'owned.dem'\n",
                ''.join(replies), 1)

    def test_accepts_two_exact_paused_fences_without_skip_ack(self):
        self.use_stable_seeks()
        self.check()

    def test_rejects_false_skip_ack_at_the_following_tick(self):
        self.use_stable_seeks()
        self.log = self.log.replace('Marked tick 2000', 'Marked tick 2001', 1)
        with self.assertRaisesRegex(ValueError, 'Seek 2000 lacks its exact fenced mark'):
            self.check()

    def test_rejects_transcript_without_natural_end(self):
        self.log = self.log.replace('Demo playback finished (2s)\n', '')
        with self.assertRaisesRegex(ValueError, 'natural EOF'):
            self.check()

    def test_rejects_native_delta_errors_even_with_eof_and_exact_seeks(self):
        original = self.log
        error = 'Ignoring CSVCMsg_UserCommands_t: delta apply failed'
        for marker in ('Demo playback finished', 'Marked tick 2000'):
            with self.subTest(marker=marker):
                # The native console can concatenate warnings without a newline.
                self.log = original.replace(marker, error * 2 + '\n' + marker, 1)
                with self.assertRaisesRegex(ValueError, 'CS2 rejected 2 user-command deltas'):
                    self.check()


class DeferredPlaybackEvidence(unittest.TestCase):
    def test_completed_and_deferred_receipts_bind_the_same_final_stage(self):
        source, output, stage_ref = ({'path': name} for name in ('source', 'output', 'stage'))
        producer = {'path': 'producer', 'sha256': 'checked'}
        saved = dict(schema='weapon-timing-upgrade.v1', producer=producer, source=source, output=output,
                     native_playback_qualified=False, preserved_events=23,
                     stages={'timing': {'receipt': stage_ref}},
                     verification={name: {'exit_code': 0, 'command': ['output'], 'log': producer}
                                   for name in ('structural', 'packet_roundtrip', 'light_probe_binding')})
        stage = dict(source=source, output=output, original_event_count=23)
        with (patch.object(playback_evidence.io, 'pin', return_value=producer),
              patch.object(playback_evidence.io, 'document', side_effect=lambda path: {
                  'offline': (producer, saved), 'stage': (stage_ref, stage),
              }[path]),
              patch.object(playback_evidence, 'pin_demo', side_effect=lambda path: {'path': path}),
              patch.object(playback_evidence, 'checked_playback', return_value={'matched': True})):
            for status, phase in (('OFFLINE_CHECKED_CANDIDATE', 'complete'), ('FAILED', 'native-playback')):
                with self.subTest(status=status):
                    saved.update(status=status, stage=phase)
                    result = playback_evidence.checked_resume('offline', 'native', 'seeks')
                    self.assertEqual(result['output'], output)
                    self.assertEqual(result['preserved_events'], 23)
                    self.assertTrue(result['native_playback_qualified'])
            saved['preserved_events'] = 22
            with self.assertRaisesRegex(ValueError, 'event counts differ'):
                playback_evidence.checked_resume('offline', 'native', 'seeks')


def _pb_varint(tag, value):
    return intents_builder.wire.encvar((tag << 3) | 0) + intents_builder.wire.encvar(value)


def _pb_bytes(tag, data):
    return intents_builder.wire.encvar((tag << 3) | 2) + intents_builder.wire.encvar(len(data)) + data


def _pb_f32(tag, value):
    return intents_builder.wire.encvar((tag << 3) | 5) + struct.pack('<f', value)


def _frame(kind, tick, body):
    return (intents_builder.wire.encvar(kind)
            + intents_builder.wire.encvar(tick)
            + intents_builder.wire.encvar(len(body))
            + body)


def _net_stream(*messages):
    bits = bitarray(endian='little')
    for msg_id, body in messages:
        if msg_id < 16:
            bits.frombytes(bytes([msg_id]))
            del bits[len(bits) - 2:]
        else:
            bits.frombytes(bytes([(msg_id & 15) | 16]))
            del bits[len(bits) - 2:]
            extra = bitarray(endian='little')
            extra.frombytes(bytes([msg_id >> 4]))
            bits.extend(extra[:4])
        bits.frombytes(intents_builder.wire.encvar(len(body)) + body)
    return bits.tobytes()


def _synthetic_demo(*, proto=14082, build=10329, tag15=None, interval=1/64,
                    origin=4464, packet_ticks=(1, 2, 3), include_warmup_zero=False,
                    userinfo_rows=()):
    header = (_pb_bytes(1, b'PBDEMS2\x00')
              + _pb_varint(2, proto)
              + _pb_bytes(5, b'de_train')
              + _pb_varint(13, build))
    if tag15 is not None:
        header += _pb_varint(15, tag15)
    frames = [_frame(1, 0xffffffff, header)]
    server_info = _pb_f32(13, interval)
    frames.append(_frame(8, 0xffffffff, _pb_bytes(3, _net_stream((40, server_info)))))
    class_entries = (
        _pb_bytes(1, _pb_varint(1, 36) + _pb_bytes(2, b'CCSPlayerController'))
        + _pb_bytes(1, _pb_varint(1, 37) + _pb_bytes(2, b'CCSPlayerPawn'))
        + _pb_bytes(1, _pb_varint(1, 42) + _pb_bytes(2, b'CKnife'))
    )
    frames.append(_frame(5, 0xffffffff, class_entries))
    if userinfo_rows:
        items = b''
        for slot, userid, xuid, name in userinfo_rows:
            pinfo = (_pb_bytes(1, name.encode('utf-8'))
                     + _pb_bytes(2, int(xuid).to_bytes(8, 'little'))
                     + _pb_varint(3, userid))
            items += _pb_bytes(2, _pb_bytes(1, str(slot).encode('ascii')) + _pb_bytes(2, pinfo))
        table = _pb_bytes(1, b'userinfo') + items
        frames.append(_frame(6, 0xffffffff, _pb_bytes(1, table)))
    if include_warmup_zero:
        pkt0 = _pb_bytes(3, _net_stream((4, _pb_varint(1, max(1, origin - 50)))))
        frames.append(_frame(7, 0, pkt0))
    for tick in packet_ticks:
        pkt = _pb_bytes(3, _net_stream((4, _pb_varint(1, origin + tick))))
        frames.append(_frame(7, tick, pkt))
    return b'PBDEMS2\0' + struct.pack('<II', 0, 0) + b''.join(frames)


class PreAg2ProtocolAndClockTests(unittest.TestCase):
    def test_derives_origin_without_header_tag_15_across_pre_ag2_protocols(self):
        with tempfile.TemporaryDirectory(dir=weapon_timing.io.SCRATCH) as td:
            for proto, build, tag15 in ((13984, 9842, None), (14055, 10231, 0),
                                        (14082, 10329, None), (14154, 10800, 5000)):
                with self.subTest(proto=proto, tag15=tag15):
                    demo = Path(td) / f'{proto}.dem'
                    demo.write_bytes(_synthetic_demo(
                        proto=proto, build=build, tag15=tag15, origin=5000,
                        packet_ticks=(1, 2, 3), include_warmup_zero=True,
                    ))
                    origin, clocks, checkpoints = intents_builder.actual_clocks(demo)
                    self.assertEqual(origin, 5000)
                    self.assertEqual(sorted(clocks), [1, 2, 3])
                    self.assertEqual(clocks[2]['server_tick'], 5002)
                    self.assertEqual(checkpoints, [])
                    pinned = weapon_timing.source_identity(demo)
                    self.assertEqual(pinned['bytes'], demo.stat().st_size)

    def test_rejects_out_of_range_protocols_and_non_64hz_interval(self):
        with tempfile.TemporaryDirectory(dir=weapon_timing.io.SCRATCH) as td:
            for proto in (13983, 14155):
                with self.subTest(proto=proto):
                    demo = Path(td) / f'bad_{proto}.dem'
                    demo.write_bytes(_synthetic_demo(proto=proto, build=9999, origin=4464))
                    with self.assertRaisesRegex(ValueError, 'pre-AG2'):
                        intents_builder.actual_clocks(demo)
                    with self.assertRaisesRegex(ValueError, 'pre-AG2'):
                        weapon_timing.source_identity(demo)
            bad_hz = Path(td) / 'bad_hz.dem'
            bad_hz.write_bytes(_synthetic_demo(proto=14082, build=10329, interval=1/128))
            with self.assertRaisesRegex(ValueError, '64 Hz'):
                weapon_timing.source_identity(bad_hz)


class VariableRosterAndDynamicUserIdTests(unittest.TestCase):
    def test_choose_points_supports_more_than_ten_pawns(self):
        roster = [dict(pawn=100 + i) for i in range(12)]
        rows = [
            dict(pawn=100 + i, tick=10 + i * 90, start=1 + i * 90, end=20 + i * 90,
                 weapon_class='CAK47', subclass=7)
            for i in range(12)
        ]
        selected = probe_planner.choose_points(rows, roster, 1100)
        self.assertEqual({r['pawn'] for r in selected}, {100 + i for i in range(12)})
        self.assertEqual(len(selected), 12)

    def test_extracts_intents_for_12_pawns_bot_reconnect_divergent_userid_and_missing_optional_fields(self):
        with tempfile.TemporaryDirectory(dir=weapon_timing.io.SCRATCH) as td:
            td_path = Path(td)
            demo = td_path / 'train_like.dem'
            # 10 opening players (controllers 4..13, slots 3..12, divergent userid = 40 + slot),
            # plus controller 14 (mid-match bot McCoy, m_steamID=0, userid=77 via player_connect),
            # plus reconnect on controller 12 (pawn 249 deleted at tick 3, pawn 438 created at tick 4).
            userinfo_rows = [(3 + i, 40 + i, 76561198000000000 + i, f'p{i}') for i in range(10)]
            demo.write_bytes(_synthetic_demo(
                proto=14082, build=10329, tag15=None, origin=7625,
                packet_ticks=(1, 2, 3, 4, 5), userinfo_rows=userinfo_rows,
            ))

            # Lifecycle: 10 opening pawns (100..109, entity 108 = 249-like deleted at tick 3),
            # bot pawn 320 created tick 2 deleted tick 4, reconnect pawn 438 created tick 4.
            life = []
            for i in range(10):
                ctrl_ent = 4 + i
                pawn_ent = 200 + i
                life.append(dict(checkpoint=False, class_id=36, class_name='CCSPlayerController',
                                 entity=ctrl_ent, kind='create', serial=100 + i, tick=0))
                life.append(dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn',
                                 entity=pawn_ent, kind='create', serial=200 + i, tick=0))
            # Delete pawn 208 (controller 12) at tick 3 and create reconnect pawn 438 at tick 4.
            life.append(dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn',
                             entity=208, kind='delete', serial=208, tick=3))
            life.append(dict(checkpoint=False, class_id=36, class_name='CCSPlayerController',
                             entity=14, kind='create', serial=114, tick=2))
            life.append(dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn',
                             entity=320, kind='create', serial=320, tick=2))
            life.append(dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn',
                             entity=320, kind='delete', serial=320, tick=4))
            life.append(dict(checkpoint=False, class_id=36, class_name='CCSPlayerController',
                             entity=14, kind='delete', serial=114, tick=4))
            life.append(dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn',
                             entity=438, kind='create', serial=438, tick=4))
            # Weapons: one knife per pawn (500..511), created at pawn create tick.
            pawn_wpns = [(200 + i, 200 + i, 500 + i, 0) for i in range(10)]
            pawn_wpns += [(320, 320, 510, 2), (438, 438, 511, 4)]
            for _, _, w_ent, w_tick in pawn_wpns:
                life.append(dict(checkpoint=False, class_id=42, class_name='CKnife',
                                 entity=w_ent, kind='create', serial=w_ent, tick=w_tick))

            # Build weapon-timeline rows and game events.
            def proj_u32(idx, ser):
                raw = idx | ((ser & 1023) << 15)
                return raw - (1 << 32) if raw >= (1 << 31) else raw

            events = [
                # Opening player 0 fires with divergent userid 40 (controller 4, NOT 40+1=41).
                dict(tick=2, name='weapon_fire', keys=dict(
                    userid=40, userid_pawn=proj_u32(200, 200), weapon='weapon_knife')),
                # Mid-match bot McCoy connects at tick 2 with userid 77 and fires at tick 3.
                dict(tick=2, name='player_connect', keys=dict(
                    userid=77, name='McCoy', xuid=0, bot=True)),
                dict(tick=3, name='weapon_fire', keys=dict(
                    userid=77, userid_pawn=proj_u32(320, 320), weapon='weapon_knife')),
                # Reconnected player (controller 12, divergent userid 48) fires on new pawn 438 at tick 5.
                dict(tick=5, name='weapon_fire', keys=dict(
                    userid=48, userid_pawn=proj_u32(438, 438), weapon='weapon_knife')),
            ]

            ctrl_paths = {
                'm_hPlayerPawn': [1], 'm_steamID': [2], 'm_iszPlayerName': [3], 'm_iTeamNum': [4],
            }
            pawn_paths = {
                'm_hController': [1], 'm_hActiveWeapon': [2], 'm_iHealth': [3], 'm_lifeState': [4],
                'm_fFlags': [5], 'm_bIsScoped': [6], 'm_bIsLookingAtWeapon': [7], 'm_bIsHoldingLookAtWeapon': [8],
            }
            # Omit optional weapon fields like m_flSeqStartTime, m_pReserveAmmo, m_flSeqFixedCycle.
            wpn_paths = {
                'm_hOuter': [1], 'm_hOwnerEntity': [2], 'm_hParent': [3],
                'm_nSubclassID': [4], 'm_iItemDefinitionIndex': [5],
            }

            def active_ctrl_pawn(ctrl_ent, tick):
                if ctrl_ent == 14:
                    return 320 | (320 << 14)
                if ctrl_ent == 12:
                    if tick >= 4:
                        return 438 | (438 << 14)
                    if tick >= 3:
                        return 0xffffff
                    return 208 | (208 << 14)
                i = ctrl_ent - 4
                return (200 + i) | ((200 + i) << 14)

            def pawn_ctrl_wire(pawn_ent):
                if pawn_ent == 320:
                    return 14 | (114 << 14)
                if pawn_ent == 438:
                    return 12 | (108 << 14)
                i = pawn_ent - 200
                return (4 + i) | ((100 + i) << 14)

            def pawn_wpn_wire(pawn_ent):
                if pawn_ent == 320:
                    return 510 | (510 << 14)
                if pawn_ent == 438:
                    return 511 | (511 << 14)
                i = pawn_ent - 200
                return (500 + i) | ((500 + i) << 14)

            def fake_check_output(cmd, **kwargs):
                exe = Path(cmd[0]).name
                if exe == 'inspect-entity-events':
                    return json.dumps(life).encode('utf-8')
                if exe == 'audit-entity-fields':
                    qdoc = json.loads(Path(cmd[2]).read_text())
                    rows = []
                    for q in qdoc['queries']:
                        t, eid, ser, cid = q['tick'], q['entity_id'], q['serial'], q['class_id']
                        req_paths = {tuple(p) for p in q['field_paths']}
                        if cid == 36:
                            if eid == 14:
                                vals = dict(m_hPlayerPawn=f'U32({active_ctrl_pawn(eid, t)})',
                                            m_steamID='U64(0)', m_iszPlayerName='String("McCoy")', m_iTeamNum='U32(2)')
                            else:
                                i = eid - 4
                                vals = dict(m_hPlayerPawn=f'U32({active_ctrl_pawn(eid, t)})',
                                            m_steamID=f'U64({76561198000000000 + i})',
                                            m_iszPlayerName=f'String("p{i}")', m_iTeamNum='U32(3)')
                            pmap = ctrl_paths
                        elif cid == 37:
                            # Test bot pawn 320 having absent m_hController at tick 2 (bound via controller->pawn).
                            hc = 0xffffff if (eid == 320 and t == 2) else pawn_ctrl_wire(eid)
                            vals = dict(m_hController=f'U32({hc})', m_hActiveWeapon=f'U32({pawn_wpn_wire(eid)})',
                                        m_iHealth='I32(100)', m_lifeState='U32(0)', m_fFlags='U32(1)',
                                        m_bIsScoped='Bool(false)', m_bIsLookingAtWeapon='Bool(false)',
                                        m_bIsHoldingLookAtWeapon='Bool(false)')
                            pmap = pawn_paths
                        else:
                            if eid == 510:
                                pw = 320 | (320 << 14)
                            elif eid == 511:
                                pw = 438 | (438 << 14)
                            else:
                                pw = (200 + (eid - 500)) | ((200 + (eid - 500)) << 14)
                            wh = eid | (eid << 14)
                            vals = dict(m_hOuter=f'U32({wh})', m_hOwnerEntity=f'U32({pw})',
                                        m_hParent=f'U32({pw})', m_nSubclassID='U32(1)',
                                        m_iItemDefinitionIndex='U32(42)')
                            pmap = wpn_paths
                        for fname, fpath in pmap.items():
                            if not req_paths or tuple(fpath) in req_paths:
                                rows.append(dict(tick=t, entity_id=eid, serial=ser, class_id=cid,
                                                 field_name=f'Entity.{fname}', field_path=fpath, value=vals[fname]))
                    return json.dumps(rows).encode('utf-8')
                raise AssertionError(f'Unexpected command: {cmd}')

            def fake_run(cmd, **kwargs):
                out_csv = Path(cmd[cmd.index('--output') + 1])
                with out_csv.open('w', newline='') as f:
                    w = csv.writer(f)
                    w.writerow(['tick', 'pawn_entity', 'handle', 'weapon_entity', 'weapon_class',
                                'subclass_id', 'item_def_index', 'resolution', 'handle_proof'])
                    w.writerow([2, 320, pawn_wpn_wire(320), 510, 'CKnife', 1, 42, 'exact_handle', 'm_hOuter'])
                    w.writerow([4, 438, pawn_wpn_wire(438), 511, 'CKnife', 1, 42, 'exact_handle', 'm_hOuter'])
                return subprocess.CompletedProcess(cmd, 0, b'', b'')

            class FakeToolset:
                def tool(self, name):
                    return Path(name)
                def receipt(self):
                    return {'fake': True}
                def check_unchanged(self):
                    return None

            out_dir = td_path / 'out'
            with (patch.object(intents_builder, 'Toolset', FakeToolset),
                  patch.object(intents_builder.subprocess, 'check_output', side_effect=fake_check_output),
                  patch.object(intents_builder.subprocess, 'run', side_effect=fake_run),
                  patch.object(intents_builder.source_weapon_events, 'read_events', return_value=events)):
                intents_builder.main(['--source', str(demo), '--out', str(out_dir)])

            doc = json.loads((out_dir / 'intents.json').read_text())
            self.assertEqual(doc['origin'], 7625)
            self.assertEqual(len(doc['roster']), 12)
            self.assertEqual(len(doc['opening']), 10)
            self.assertEqual(doc['bound_action_count'], 3)
            self.assertEqual(len(doc['unresolved_actions']), 0)
            self.assertEqual(len(doc['unresolved_hold_generations']), 0)
            bot = next(r for r in doc['roster'] if r['pawn'] == 320)
            self.assertEqual(bot['steam_id'], '0')
            self.assertEqual((bot['first_tick'], bot['last_tick']), (2, 3))
            reconn = next(r for r in doc['roster'] if r['pawn'] == 438)
            self.assertEqual((reconn['first_tick'], reconn['last_tick']), (4, 5))
            deleted = next(r for r in doc['roster'] if r['pawn'] == 208)
            self.assertEqual((deleted['first_tick'], deleted['last_tick']), (1, 2))
            holds_by_pawn = {h['pawn']: h for h in doc['hold_intervals']}
            self.assertEqual((holds_by_pawn[208]['start'], holds_by_pawn[208]['end']), (1, 2))
            self.assertEqual((holds_by_pawn[320]['start'], holds_by_pawn[320]['end']), (2, 3))
            self.assertEqual((holds_by_pawn[438]['start'], holds_by_pawn[438]['end']), (4, 5))

    def test_trace_builder_degrades_missing_optional_fields_into_gaps_on_13984(self):
        with tempfile.TemporaryDirectory(dir=weapon_timing.io.SCRATCH) as td:
            td_path = Path(td)
            demo = td_path / 'mirage_13984.dem'
            demo.write_bytes(_synthetic_demo(proto=13984, build=9842, tag15=None, origin=4464, packet_ticks=(1, 2)))
            demo_ref = intents_builder.pin_demo(demo)

            pawn_wire = 104 | (215 << 14)
            wpn_handle = 500 | (500 << 14)
            actor = dict(controller=1, controller_serial=81, player='p0', steam_id='76561198000000001',
                         pawn=104, pawn_wire=pawn_wire, team=3, first_tick=1, last_tick=2)
            intents_path = td_path / 'intents.json'
            intents_doc = dict(
                schema='legacy-source-action-intents.v1', source=demo_ref, origin=4464, interval=1/64,
                checkpoints=[], roster=[actor], opening=[], actions=[], unresolved_actions=[],
                hold_intervals=[dict(pawn=104, pawn_wire=pawn_wire, start=1, end=2, handle=wpn_handle,
                                     begin_kind='opening_state', draw_intent_observed=False,
                                     weapon_generation=dict(entity=500, serial=500, class_id=42, class_name='CKnife'))],
            )
            intents_path.write_text(json.dumps(intents_doc))
            actor_sig_path = td_path / 'actor_sig.json'
            # Missing optional m_flSeqStartTime / m_fLastShotTime / m_nNext*AttackTick on 13984 knife.
            enc = SignalDeltas()
            pawn_sample = dict(m_hController=1 | (81 << 14), m_hActiveWeapon=wpn_handle,
                               m_iHealth=100, m_lifeState=0, m_bIsScoped=False,
                               m_bIsLookingAtWeapon=False, m_bIsHoldingLookAtWeapon=False)
            wpn_sample = dict(m_hOuter=wpn_handle, m_hOwnerEntity=pawn_wire, m_hParent=pawn_wire,
                              m_iItemDefinitionIndex=42, m_nSubclassID=1)
            enc.observe(1, wpn_handle, pawn_sample, wpn_sample)
            enc.observe(2, wpn_handle, pawn_sample, wpn_sample)
            actor_sig_doc = dict(
                schema='legacy-actor-timing-signals.v1', actor=actor,
                changes=enc.records,
            )
            actor_sig_path.write_text(json.dumps(actor_sig_doc))
            signals_path = td_path / 'signals.json'
            signals_doc = dict(
                schema='legacy-timing-signals.v1', source=demo_ref, intents=trace_builder.io.pin(intents_path),
                origin=4464, interval=1/64, observed_ticks=[1, 2], checkpoints=[], packet_gaps=[],
                sparse_roundtrip_exact=True, controller_conflict_count=0,
                actors=[dict(actor=actor, signals=trace_builder.io.pin(actor_sig_path))],
            )
            signals_path.write_text(json.dumps(signals_doc))

            class FakeBank:
                def __init__(self, *a, **kw):
                    self.vpk_ref = {'sha256': '0' * 64}
                def get(self, path):
                    raise ValueError('missing bank resource')
                def weapon(self, name):
                    raise ValueError('missing bank weapon')
                def receipt(self):
                    return {'fake': True}

            class FakeActionData:
                def __init__(self, bank):
                    pass
                def get(self, weapon):
                    raise ValueError('absent')
                def receipt(self, names):
                    return {'fake': True}

            class FakeToolset:
                def tool(self, name):
                    return Path(name)
                def check_unchanged(self):
                    return None

            life = [
                dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn', entity=104, kind='create', serial=215, tick=1),
                dict(checkpoint=False, class_id=42, class_name='CKnife', entity=500, kind='create', serial=500, tick=1),
            ]
            out_dir = td_path / 'trace'
            with (patch.object(trace_builder, 'ResourceBank', FakeBank),
                  patch.object(trace_builder, 'WeaponActionData', FakeActionData),
                  patch.object(trace_builder, 'Toolset', FakeToolset),
                  patch.object(trace_builder.SourceWeaponTimingSequence, 'weapon_kind', return_value='knife'),
                  patch.object(trace_builder, 'item_models', return_value={'items': [{'item_def_index': 42, 'name': 'weapon_knife'}]}),
                  patch.object(trace_builder, 'opening_profile', return_value=(None, None)),
                  patch.object(trace_builder, 'driver_profile', return_value={'client': {'sha256': '0' * 64}}),
                  patch.object(trace_builder.subprocess, 'check_output', return_value=json.dumps(life).encode('utf-8')),
                  patch.object(trace_builder.source_weapon_events, 'read_events', return_value=[])):
                trace_builder.main([
                    '--signals', str(signals_path), '--resource-bank', str(td_path),
                    '--exporter', str(td_path), '--vrf-library', str(td_path), '--out', str(out_dir),
                ])

            trace_doc = json.loads((out_dir / 'trace.json').read_text())
            self.assertEqual(trace_doc['counts'], {'gap': 2})
            self.assertEqual(trace_doc['gap_reasons'], {'opening_knife_phase': 2})

    def test_signals_and_bounded_plans_handle_variable_actor_lifetimes(self):
        with tempfile.TemporaryDirectory(dir=weapon_timing.io.SCRATCH) as td:
            td_path = Path(td)
            demo = td_path / 'var_life.dem'
            demo.write_bytes(_synthetic_demo(
                proto=14082, build=10329, tag15=None, origin=7625, packet_ticks=(1, 2, 3, 4),
            ))
            demo_ref = intents_builder.pin_demo(demo)

            # Actor A: opening [1..2] deleted at tick 3; Actor B: mid-match bot [2..4] with m_hController=0xffffff at tick 2.
            actor_a = dict(controller=4, controller_serial=100, player='p0', steam_id='76561198000000001',
                           pawn=200, pawn_wire=200 | (200 << 14), team=3, first_tick=1, last_tick=2)
            actor_b = dict(controller=14, controller_serial=114, player='McCoy', steam_id='0',
                           pawn=320, pawn_wire=320 | (320 << 14), team=2, first_tick=2, last_tick=4)
            wpn_a = 500 | (500 << 14)
            wpn_b = 510 | (510 << 14)
            intents_path = td_path / 'intents.json'
            intents_doc = dict(
                schema='legacy-source-action-intents.v1', source=demo_ref, origin=7625, interval=1/64,
                checkpoints=[], roster=[actor_a, actor_b], opening=[], actions=[], unresolved_actions=[],
                unresolved_hold_generations=[],
                hold_intervals=[
                    dict(pawn=200, pawn_wire=actor_a['pawn_wire'], start=1, end=2, handle=wpn_a,
                         begin_kind='opening_state', draw_intent_observed=False,
                         weapon_generation=dict(entity=500, serial=500, class_id=42, class_name='CKnife')),
                    dict(pawn=320, pawn_wire=actor_b['pawn_wire'], start=2, end=4, handle=0xffffff,
                         begin_kind='opening_state', draw_intent_observed=False, weapon_generation=None),
                ],
            )
            intents_path.write_text(json.dumps(intents_doc))

            life = [
                dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn', entity=200, kind='create', serial=200, tick=0),
                dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn', entity=200, kind='delete', serial=200, tick=3),
                dict(checkpoint=False, class_id=37, class_name='CCSPlayerPawn', entity=320, kind='create', serial=320, tick=2),
                dict(checkpoint=False, class_id=42, class_name='CKnife', entity=500, kind='create', serial=500, tick=0),
            ]
            pawn_paths = {
                'm_hController': [1], 'm_hActiveWeapon': [2], 'm_iHealth': [3], 'm_lifeState': [4],
                'm_bIsScoped': [5], 'm_bIsLookingAtWeapon': [6], 'm_bIsHoldingLookAtWeapon': [7],
            }
            wpn_paths = {
                'm_hOuter': [1], 'm_hOwnerEntity': [2], 'm_hParent': [3],
                'm_iItemDefinitionIndex': [4], 'm_nSubclassID': [5],
            }

            def fake_check_output(cmd, **kwargs):
                exe = Path(cmd[0]).name
                if exe == 'inspect-entity-events':
                    return json.dumps(life).encode('utf-8')
                if exe == 'audit-entity-fields':
                    qdoc = json.loads(Path(cmd[2]).read_text())
                    rows = []
                    for q in qdoc['queries']:
                        t, eid, ser, cid = q['tick'], q['entity_id'], q['serial'], q['class_id']
                        req = {tuple(p) for p in q['field_paths']}
                        if cid == 37:
                            if eid == 200:
                                vals = dict(m_hController=f'U32({4 | (100 << 14)})', m_hActiveWeapon=f'U32({wpn_a})',
                                            m_iHealth='I32(100)', m_lifeState='U32(0)', m_bIsScoped='Bool(false)',
                                            m_bIsLookingAtWeapon='Bool(false)', m_bIsHoldingLookAtWeapon='Bool(false)')
                            else:
                                hc = 0xffffff if t == 2 else (14 | (114 << 14))
                                ls = 2 if t == 2 else 0
                                vals = dict(m_hController=f'U32({hc})', m_hActiveWeapon=f'U32({0xffffff})',
                                            m_iHealth='I32(100)', m_lifeState=f'U32({ls})', m_bIsScoped='Bool(false)',
                                            m_bIsLookingAtWeapon='Bool(false)', m_bIsHoldingLookAtWeapon='Bool(false)')
                            pmap = pawn_paths
                        else:
                            vals = dict(m_hOuter=f'U32({wpn_a})', m_hOwnerEntity=f'U32({actor_a["pawn_wire"]})',
                                        m_hParent=f'U32({actor_a["pawn_wire"]})', m_iItemDefinitionIndex='U32(42)',
                                        m_nSubclassID='U32(1)')
                            pmap = wpn_paths
                        for fname, fpath in pmap.items():
                            if not req or tuple(fpath) in req:
                                rows.append(dict(tick=t, entity_id=eid, serial=ser, class_id=cid,
                                                 field_name=f'Entity.{fname}', field_path=fpath, value=vals[fname]))
                    return json.dumps(rows).encode('utf-8')
                raise AssertionError(f'Unexpected command: {cmd}')

            class FakeToolset:
                def tool(self, name):
                    return Path(name)
                def receipt(self):
                    return {'fake': True}
                def check_unchanged(self):
                    return None

            sig_dir = td_path / 'signals'
            with (patch.object(signals_builder, 'Toolset', FakeToolset),
                  patch.object(signals_builder.subprocess, 'check_output', side_effect=fake_check_output)):
                signals_builder.main(['--intents', str(intents_path), '--out', str(sig_dir)])

            sig_doc = json.loads((sig_dir / 'signals.json').read_text())
            self.assertEqual(sig_doc['controller_conflict_count'], 0)
            self.assertEqual(sig_doc['controller_links'], {'current_verified': 4, 'dead_released': 1})
            self.assertEqual(sig_doc['snapshot_count'], 5)
            self.assertEqual([(a['first_tick'], a['last_tick']) for a in sig_doc['actors']], [(1, 2), (2, 4)])

            # Verify apply_bounded_timing_timeline_v1.plans handles both disjoint lifetimes and reset at delete tick 3.
            sig_a = json.loads(Path(sig_doc['actors'][0]['signals']['path']).read_text())
            sig_b = json.loads(Path(sig_doc['actors'][1]['signals']['path']).read_text())
            trace_a = dict(first_tick=1, last_tick=2, spans=[dict(start=1, end=2, status='built_pending_native', reason=None)],
                           recipes=[dict(tick=1, handle=wpn_a, state=50, timestamp=1.0, hex='aa',
                                         outgoing_handle=None, outgoing_state=None)])
            trace_b = dict(first_tick=2, last_tick=4, spans=[dict(start=2, end=4, status='gap', reason='source_dead_no_weapon')],
                           recipes=[])
            actors_input = [
                ((200, 37, 200), actor_a['pawn_wire'], trace_a, sig_a['changes']),
                ((320, 37, 320), actor_b['pawn_wire'], trace_b, sig_b['changes']),
            ]
            weapons_map = {wpn_a: ((500, 42, 500), ((1,), (2,)), ((3,),))}
            lifetimes = timeline_pilot.Lifetimes(life)
            planned = list(bounded_timeline.plans(
                actors_input, [1, 2, 3, 4], set(), (99,), (2,), weapons_map, lifetimes,
            ))
            # Tick 0 seed for opening actor A, then ticks 1..4; at tick 3 (actor A deleted), wpn_a gets a reset request.
            self.assertEqual([row[0] for row in planned], [0, 1, 2, 3, 4])
            self.assertEqual(list(planned[3][3]), [(500, 42, 500)])


if __name__ == '__main__':
    unittest.main()

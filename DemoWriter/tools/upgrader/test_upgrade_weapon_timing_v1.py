"""Exercise the public timing route without starting a native client."""

from pathlib import Path
import subprocess
import struct
import sys
import unittest
from unittest.mock import patch

from . import reapply_verified_airborne_root_attachment_v1 as airborne_repair
from . import check_native_body_switch_receipt_v1 as body_evidence
from . import check_native_playback_receipt_v1 as playback_evidence
from .check_native_playback_receipt_v1 import check_observations
from . import reapply_r22_awp_jumps_v1 as r22_jumps


ENTRY = Path(__file__).with_name('upgrade_demo.py')


def invoke(*args):
    return subprocess.run([sys.executable, '-B', str(ENTRY), '--weapon-timing', *args],
                          capture_output=True, text=True, timeout=30)


class PublicWeaponTiming(unittest.TestCase):
    def test_public_help(self):
        result = invoke('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        for option in ('--base-receipt', '--timing-trace', '--timing-receipt', '--body-composition',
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


if __name__ == '__main__':
    unittest.main()

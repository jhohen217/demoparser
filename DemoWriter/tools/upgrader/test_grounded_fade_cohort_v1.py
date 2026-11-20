"""Exercise mixed packet kinds and multiple repair windows for one pawn."""

from pathlib import Path
import tempfile
import unittest

from .apply_grounded_fade_cohort_v1 import (
    deferred_rejoin, direction_handoff, early_rejoin, source_stop, split_turn_rejoin, verify_frames, walking_handoff,
)


class GroundedFadeCohortTests(unittest.TestCase):
    def test_split_rejoin_preserves_cadence_during_turn_and_restores_before_walk(self):
        first = 100
        phases = [(k*1200)%65536 for k in range(100)]
        turn = dict(tick=136,protected_through=139)
        walk = dict(first_mixed=176)
        for initial in (-16000,16000):
            offsets,restore,policy = split_turn_rejoin(phases,initial,first,turn,walk)
            self.assertEqual((restore,policy['correction_zones']), (175,((104,133),(140,175))))
            self.assertEqual(offsets[:4],[initial]*4)
            self.assertEqual(len(set(offsets[33:40])),1)
            self.assertEqual(offsets[75:],[0]*25)
            self.assertTrue(all(0<=(b-a)*(-1 if initial>0 else 1)<=300 for a,b in zip(offsets,offsets[1:])))
        with self.assertRaisesRegex(ValueError,'cadence budget'):
            split_turn_rejoin(phases,20000,first,turn,walk)

    def test_walking_handoff_keeps_only_the_outgoing_run_clock(self):
        first = 100
        run = ([0, 1], [('run_e', 'rifle'), ('run_ne', 'rifle')])
        mixed = ([0, 1, 3], [('run_e', 'rifle'), ('walk_e', 'rifle'), ('run_ne', 'rifle')])
        walk = ([0, 1], [('walk_e', 'rifle'), ('idle', 'rifle')])
        prefixes = [run]*6 + [mixed]*3 + [walk]*6
        trajectory = {'samples':[dict(tick=t,position_delta=[dx,0])
                                 for t,dx in enumerate((2.5,2.0,1.6,1.0,.5),105)]}
        selected,restore,details = walking_handoff(trajectory,prefixes,first,110)
        self.assertEqual((details['first_mixed'],details['last_mixed'],restore), (104,106,107))
        self.assertEqual(selected[:6],prefixes[:6])
        self.assertEqual(selected[6:9],[([0,3],run[1])]*3)
        self.assertEqual(selected[9:],prefixes[9:])
        with self.assertRaisesRegex(ValueError,'No authored run-to-walk blend'):
            walking_handoff(trajectory,[run]*9 + [walk]*6,first,110)
        trajectory['samples'][2]['position_delta'] = [2.1,0]
        with self.assertRaisesRegex(ValueError,'No authored run-to-walk blend'):
            walking_handoff(trajectory,prefixes,first,110)

    def test_deferred_rejoin_preserves_the_full_turn_and_stays_within_cap(self):
        first = 100
        phases = [(k*1200)%65536 for k in range(100)]
        for offset in (8000,-8000):
            values, restore, policy = deferred_rejoin(phases,offset,first,120,151)
            self.assertEqual(restore,150)
            self.assertEqual(values[:21],[offset]*21)
            self.assertEqual(values[50:],[0]*50)
            self.assertTrue(all(abs(b-a)<=400 for a,b in zip(values,values[1:])))
            self.assertLess(abs(values[21]-values[20]),400)
            self.assertLess(abs(values[50]-values[49]),400)
            self.assertGreaterEqual(policy['capacity_counts'],abs(offset))
        with self.assertRaisesRegex(ValueError,'cadence budget'):
            deferred_rejoin(phases,13000,first,120,151)

    def test_handoff_uses_source_heading_and_gait_roles(self):
        old = [(r,'rifle') for r in ('run_n','walk_n','run_nw')]
        new = [(r,'rifle') for r in ('run_ne','walk_n','run_n')]
        first = 100
        prefixes = [(None,old)]*8 + [(None,new)]*10
        trace = {'rows':[dict(source_tick=t,position_velocity=[x,180,0],source_eye=110,source_body=110)
                         for t,x in zip(range(102,112),range(-135,-35,10))]}
        result = direction_handoff(trace,prefixes,first)
        self.assertEqual((result['tick'],result['protected_through']),(106,109))
        trace['rows'][-3]['source_eye'] = 125
        with self.assertRaisesRegex(ValueError,'direction handoff'):
            direction_handoff(trace,prefixes,first)

    def test_source_trajectories_distinguish_axis_and_planted_stops(self):
        def samples(deltas):
            return {'samples':[dict(tick=t,position_delta=xy,flags=1,weapon=7)
                               for t,xy in enumerate(deltas,11)]}

        self.assertEqual(source_stop(samples([[1.9,-2.7],[1.4,-2.7],[0,-2.7],[0,-2.7],[0,-2.7]]),15),
                         (13,'axial_stop'))
        self.assertEqual(source_stop(samples([[.25,1.2],[.2,.8],[.14,.44],[.08,.06],[.01,0]]),13),
                         (13,'planted_stop'))
        with self.assertRaisesRegex(ValueError,'does not support'):
            source_stop(samples([[1.1,1.1]]*5),13)

    def test_early_rejoin_uses_the_slowest_bound_that_meets_the_source_deadline(self):
        phase = [(tick*1200)%65536 for tick in range(120)]
        offsets, stop, policy = early_rejoin(phase,20000,100,190)
        self.assertEqual(policy['cadence_denominator'],3)
        self.assertEqual(stop,100+offsets.index(0))
        self.assertLessEqual(stop,186)
        with self.assertRaisesRegex(ValueError,'before the source stop'):
            early_rejoin(phase,20000,100,150)

    def test_retained_checkpoint_and_fresh_window_keep_separate_counts(self):
        header = b'PBDEMS2\0' + b'\0' * 8

        def packet(kind, tick, byte):
            return bytes((kind, tick, 1, byte))

        base = [packet(kind,tick,0) for kind,tick in [(7,8),(13,8),(7,9),(7,10),(7,11),(7,12)]]
        edited = [packet(7,8,1),packet(13,8,1),base[2],base[3],packet(7,11,2),base[5]]
        parts = [
            dict(pawn=99,first=8,stop=9,checkpoints=[8],changed_kinds={'7':1,'13':1},
                 frames={(7,8):edited[0],(13,8):edited[1],(7,9):edited[2]}),
            dict(pawn=99,first=11,stop=12,checkpoints=[]),
        ]
        with tempfile.TemporaryDirectory() as temp:
            parent, candidate = Path(temp)/'parent.dem',Path(temp)/'candidate.dem'
            parent.write_bytes(header+b''.join(base))
            candidate.write_bytes(header+b''.join(edited))
            self.assertEqual(verify_frames(parent,candidate,parts),{(99,8):{'7':1,'13':1},(99,11):{'7':1}})
            edited[1] = base[1]
            candidate.write_bytes(header+b''.join(edited))
            with self.assertRaisesRegex(ValueError,'Retained packet differs'):
                verify_frames(parent,candidate,parts)

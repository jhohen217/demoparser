import unittest
import io
import json
from bitarray.util import int2ba
from .build_legacy_timing_timeline_pilot_v1 import timeline,Lifetimes,reset_disposition,verify_timing_packets,wire
from .stream_entity_audit_v1 import rows
from .current_capture_2000939.follow_observer_target_v1 import follow


class TimelinePilotTests(unittest.TestCase):
    def test_rebased_output_requires_exact_packet_clock_and_checkpoint_layout(self):
        def field(tag, data):
            return wire.encvar((tag << 3) | 2) + wire.encvar(len(data)) + data

        def packet(kind, tick, server_tick):
            clock = b'\x08' + wire.encvar(server_tick)
            stream = int2ba(4, length=6, endian='little')
            stream.frombytes(wire.encvar(len(clock)) + clock)
            data = field(3, stream.tobytes())
            if kind == 13:
                data = field(2, data)
            return wire.encvar(kind) + wire.encvar(tick) + wire.encvar(len(data)) + data

        header = b'PBDEMS2\0' + bytes(8)
        signals = dict(origin=900, checkpoints=[1], observed_ticks=[1, 3])
        opening = packet(13, 1, 901)
        later = packet(7, 3, 903)
        verify_timing_packets(header + opening + later, signals)
        with self.assertRaisesRegex(ValueError, 'network clock'):
            verify_timing_packets(header + opening + packet(7, 3, 904), signals)
        with self.assertRaisesRegex(ValueError, 'checkpoint labels'):
            verify_timing_packets(header + packet(7, 1, 901) + later, signals)
        for alternate in (later + opening, opening + later + later, opening):
            with self.assertRaisesRegex(ValueError, 'packet labels'):
                verify_timing_packets(header + alternate, signals)
        shared = dict(signals, checkpoints=[1, 3])
        self.assertEqual(verify_timing_packets(header + opening + later + packet(13, 3, 903), shared),
                         [(13, 1), (7, 3), (13, 3)])
        match = dict(signals, checkpoints=[0], observed_ticks=[3])
        full_opening = packet(7, 0, 900) + packet(13, 0, 900)
        self.assertEqual(verify_timing_packets(header + full_opening + later, match),
                         [(7, 0), (13, 0), (7, 3)])
        with self.assertRaisesRegex(ValueError, 'network clock'):
            verify_timing_packets(header + packet(13, 0, 899) + later, match)

    def test_old_owner_reset_does_not_clobber_the_current_owners_weapon(self):
        self.assertEqual(reset_disposition({152},{213},source_override=True),'skip_transferred_owner')
        self.assertEqual(reset_disposition({152},{213},source_override=False),'skip_transferred_owner')
        self.assertEqual(reset_disposition({152},{152},source_override=True),'keep_source_constructed_fields')
        self.assertEqual(reset_disposition({152},{152},source_override=False),'restore_base')
        self.assertEqual(reset_disposition({152},set(),source_override=False),'restore_base')
        with self.assertRaises(ValueError):reset_disposition({152},{152,213},source_override=False)

    def test_numeric_player_name_uses_bounded_cycle_and_exact_target(self):
        selected=[0];commands=[]
        def send(*args):
            commands.extend(args)
            if args==('spec_next',):selected[0]+=1
        def observe():return dict(mode=2,target_wire_handle=[100,200,300][min(selected[0],2)])
        result=follow(send,lambda _:None,observe,player='47roMAN',mode=2,wire=300)
        self.assertEqual(result['cycle_steps'],2)
        self.assertEqual(result['witness']['target_wire_handle'],300)
        self.assertEqual(commands.count('spec_next'),2)
        with self.assertRaisesRegex(ValueError,'ten verified cycles'):
            follow(send,lambda _:None,observe,player='47roMAN',mode=3,wire=300)

    def test_numeric_name_uses_source_slot_and_still_requires_the_exact_pawn(self):
        commands=[]
        result=follow(lambda *args:commands.extend(args),lambda _:None,
            lambda:dict(mode=3,target_wire_handle=300),player='47roMAN',mode=3,wire=300,
            controller_index=8)
        self.assertEqual(result['method'],'source_controller_slot')
        self.assertIn('spec_player 8',commands)
        with self.assertRaises(ValueError):
            follow(lambda *args:None,lambda _:None,lambda:dict(mode=3,target_wire_handle=300),
                player='47roMAN',mode=3,wire=300,controller_index=65)

    def test_streamed_raw_audit_is_lossless_across_utf8_and_object_boundaries(self):
        expected=[dict(value='\u00e9\u96ea',field_path=[1,2]),dict(value='brackets ], { escaped "',tick=3)]
        data=json.dumps(expected,ensure_ascii=False,indent=2).encode('utf8')
        for size in (1,2,13,65536):self.assertEqual(list(rows(io.BytesIO(data),chunk_size=size)),expected)
        for data in (b'[{},]',b'[{} {}]',b'[{}',b'{}',b'[]true',b'[1]'):
            with self.assertRaises(ValueError):list(rows(io.BytesIO(data),chunk_size=1))
        with self.assertRaisesRegex(ValueError,'bound'):list(rows(io.BytesIO(b'[{"big":"'+b'a'*100+b'"}]'),item_limit=32,chunk_size=8))

    def test_gap_and_death_never_carry_an_earlier_weapon_recipe(self):
        actor=dict(spans=[dict(start=1,end=2,status='built_pending_native',reason=None),
            dict(start=3,end=3,status='gap',reason='outgoing'),
            dict(start=4,end=5,status='built_pending_native',reason=None),
            dict(start=6,end=6,status='not_required_dead',reason=None)],
            recipes=[dict(tick=1,handle=123,hex='01'),dict(tick=4,handle=456,hex='02')])
        rows=list(timeline(actor,[1,2,3,4,6]))
        self.assertEqual([r.get('handle') for r in rows],[123,123,None,456,None])
        self.assertNotIn('hex',rows[2]); self.assertNotIn('hex',rows[-1])
        actor['recipes'].pop()
        with self.assertRaisesRegex(ValueError,'seed after gap'):list(timeline(actor,[1,4]))

    def test_checkpoint_absence_delete_and_slot_reuse_refuse_old_generation(self):
        def event(t,kind,serial=7,checkpoint=False):
            return dict(tick=t,kind=kind,entity=8,class_id=9,serial=serial,checkpoint=checkpoint)
        life=Lifetimes([event(0,'create'),dict(event(2,'create',checkpoint=True),entity=10),
            event(3,'delete'),event(4,'create',serial=8)])
        self.assertTrue(life.present(1,(8,9,7)))
        self.assertFalse(life.present(2,(8,9,7)))
        self.assertFalse(life.present(3,(8,9,7)))
        self.assertFalse(life.present(4,(8,9,7)))
        self.assertTrue(life.present(4,(8,9,8)))


if __name__=='__main__':unittest.main()

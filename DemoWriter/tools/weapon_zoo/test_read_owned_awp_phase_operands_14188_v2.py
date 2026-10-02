import struct
import unittest
from pathlib import Path

from tools.weapon_zoo import read_owned_anim_controller_words_14188_v1 as old
from tools.weapon_zoo import read_owned_awp_phase_operands_14188_v2 as m


def fixture():
    r, a, chunk, index = __import__(
        'tools.weapon_zoo.test_read_owned_anim_controller_words_14188_v1',
        fromlist=['fixture']).fixture()
    _, system, client, size, anim, animsize, record, pid, owner, receipt, schema = a
    e = int(record['identity']['entity'], 0)
    h = record['identity']['handle']
    # Rebind the fixture AWP to the exact current-client RTTI/COL pair pinned by
    # the static proof; all original V1 identity/model/owner paths remain real.
    typ = 0x15000
    vtable = client + m.AWP_VTABLE_RVA
    locator = client + m.AWP_LOCATOR_RVA
    r.u(e, vtable)
    r.u(vtable - 8, locator)
    r.put(locator, struct.pack('<6I', 1, 0, 0, typ, 0x888, m.AWP_LOCATOR_RVA))
    r.names[client + typ + 16] = '.?AVC_WeaponAWP@@'
    # The getter slot and code are data-read only, matching the frozen proof.
    r.u(vtable + m.GETTER_SLOT, client + m.GETTER_RVA)
    r.put(client + m.GETTER_RVA, m.GETTER_CODE)
    # FUN_180AAF960's qualified provider chain: inline controller+8 -> holder,
    # holder+0x30 -> exact AWP entity.
    controller = int(record['identity']['entity'], 0)  # overwritten by V1's acquired pointer below
    controller = int(old.stage.acquire(r, {
        'capture_id': pid, 'target_full_handle': hex(h), 'process_id': pid,
        'process_creation_time': str(owner['created_utc_ticks']),
        'client_sha256': old.build.CLIENT_SHA256,
        'animationsystem_sha256': old.stage.ANIM_SHA256,
        'entity_ptr': e, 'binding_receipt_sha256': receipt,
        'process_birth_verified': True, 'module_identity_verified': True,
        'body_component_kind': 'CBodyComponentBaseAnimGraph',
        'body_component_type_verified': True, 'scene_node_kind': 'CSkeletonInstance',
        'scene_node_type_verified': True,
        'module_ranges': {'client': [client, size], 'animationsystem': [anim, animsize]},
    })['before']['animation_controller_ptr'], 0)
    holder = 0x2D000000
    r.u(controller + 8, holder)
    r.u(holder + 0x30, e)
    r.put(controller + 0xC8, struct.pack('<f', 0.25))
    r.put(e + 0x240, struct.pack('<fIfI', 0.5, 7, 0.75, 9))
    r.put(e + 0x250, b'\x01')
    r.put(client + m.GLOBAL_INDEX0, struct.pack('<i', 1))
    record['identity'] = old.owned.identity(r, system, h & 0x7FFF, client, size)
    record['presentation']['owner_handle'] = record['presentation']['owner']['handle']
    return r, (r, system, client, size, anim, animsize, record, pid, owner, receipt, schema), controller, holder, e


class PhaseOperands(unittest.TestCase):
    def test_actual_v1_sample_wrap_reads_typed_raw_operands(self):
        r, args, controller, holder, entity = fixture()
        original_sample = m.v1.sample
        result = m.sample_with_operands(*args)
        self.assertIs(m.v1.sample, original_sample)
        self.assertTrue(result['original_sample_stable'])
        self.assertTrue(result['provider_chain_stable'])
        self.assertEqual(result['provider_chain_before']['provider'], entity)
        self.assertEqual(result['phase_operands']['controller_c8']['f32'], 0.25)
        self.assertEqual(result['phase_operands']['context_240_24f']['raw_hex'],
                         struct.pack('<fIfI', 0.5, 7, 0.75, 9).hex())
        self.assertEqual(result['phase_operands']['context_250_dirty_byte']['u8'], 1)
        self.assertEqual(result['phase_operands']['client_global_21bb0a8']['i32'], 1)

    def test_provider_alias_to_other_entity_is_refused(self):
        r, args, controller, holder, entity = fixture()
        r.u(holder + 0x30, entity + 0x1000)
        with self.assertRaisesRegex(ValueError, 'exact freshly bound AWP'):
            m.sample_with_operands(*args)

    def test_getter_vtable_target_or_code_drift_is_refused(self):
        r, args, controller, holder, entity = fixture()
        r.u(args[2] + m.AWP_VTABLE_RVA + m.GETTER_SLOT, args[2] + m.GETTER_RVA + 8)
        with self.assertRaisesRegex(ValueError, 'getter target'):
            m.sample_with_operands(*args)
        r, args, controller, holder, entity = fixture()
        r.put(args[2] + m.GETTER_RVA, b'\x90\x90\x90\x90')
        with self.assertRaisesRegex(ValueError, 'getter bytes'):
            m.sample_with_operands(*args)

    def test_provider_vtable_identity_or_chain_movement_is_refused(self):
        r, args, controller, holder, entity = fixture()
        wrong_vtable = args[2] + m.AWP_VTABLE_RVA + 0x100
        r.u(entity, wrong_vtable)
        r.u(wrong_vtable - 8, args[2] + m.AWP_LOCATOR_RVA)
        with self.assertRaisesRegex(ValueError, 'Fresh AWP full generation'):
            m.sample_with_operands(*args)
        r, args, controller, holder, entity = fixture()
        original_read = r.read
        changed = {'done': False}
        def moving_provider(address, size):
            raw = original_read(address, size)
            if address == holder + 0x30 and not changed['done']:
                changed['done'] = True
                r.u(holder + 0x30, entity + 0x1000)
            return raw
        r.read = moving_provider
        with self.assertRaisesRegex(ValueError, 'exact freshly bound AWP'):
            m.sample_with_operands(*args)

    def test_nonfinite_controller_or_context_float_is_refused(self):
        r, args, controller, holder, entity = fixture()
        r.put(controller + 0xC8, struct.pack('<I', 0x7FC00000))
        with self.assertRaisesRegex(ValueError, 'Nonfinite'):
            m.sample_with_operands(*args)
        r, args, controller, holder, entity = fixture()
        r.put(entity + 0x248, struct.pack('<I', 0x7FC00000))
        with self.assertRaisesRegex(ValueError, 'Nonfinite'):
            m.sample_with_operands(*args)

    def test_v1_sample_change_around_operands_is_refused(self):
        r, args, controller, holder, entity = fixture()
        original_read = r.read
        changed = {'done': False}
        def changing_clock(address, size):
            raw = original_read(address, size)
            if address == entity + 0x3B4 and not changed['done']:
                changed['done'] = True
                r.put(entity + 0x3B4, struct.pack('<f', 11.0))
            return raw
        r.read = changing_clock
        with self.assertRaisesRegex(ValueError, 'V1 sample changed'):
            m.sample_with_operands(*args)

    def test_initial_three_module_path_and_hash_gate_fails_before_collection(self):
        game = m.v1.owned.GAME
        expected = {
            'client.dll': (game / 'csgo/bin/win64/client.dll', m.v1.build.CLIENT_SHA256),
            'engine2.dll': (game / 'bin/win64/engine2.dll', m.v1.build.ENGINE2_SHA256),
            'animationsystem.dll': (game / 'bin/win64/animationsystem.dll', m.v1.stage.ANIM_SHA256),
        }
        class Reader:
            calls = 0
            def module_sha256(self, base):
                self.calls += 1
                return ('', '0' * 64)
        wrong_path = {name: (0x180000000 + n * 0x100000, Path('C:/wrong/' + name))
                      for n, name in enumerate(expected)}
        reader = Reader()
        with self.assertRaisesRegex(ValueError, 'Initial client.dll loaded path'):
            m.qualify_loaded_modules(reader, wrong_path)
        self.assertEqual(reader.calls, 0)
        right_paths = {name: (0x180000000 + n * 0x100000, row[0])
                       for n, (name, row) in enumerate(expected.items())}
        with self.assertRaisesRegex(ValueError, 'Initial client.dll module hash'):
            m.qualify_loaded_modules(reader, right_paths)
        self.assertEqual(reader.calls, 1)


if __name__ == '__main__':
    unittest.main()

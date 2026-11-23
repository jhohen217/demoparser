import copy
import struct
import unittest

import cramjam

from resource_manifest_codec import BitWriter, decode_manifest, encode_manifest_raw
from replace_resource_manifest_paths import digest, repair, manifest_inventory, _encode_network_message
from restore_probe import encvar, fields, frames, messages


OLD = "maps/de_nuke/entities/19794_window_additive_19794_2.vmdl"
NEW = "maps/de_nuke/entities/21604_window_additive_21604_2.vmdl"


def field(number, value):
    return encvar(number * 8 + 2) + encvar(len(value)) + value


def blob():
    writer = BitWriter()
    for count in (1, 1, 1):
        writer.write(count, 16)
    writer.write_c_string("vmdl")
    writer.write_c_string("maps/de_nuke/entities/")
    writer.write(0, 1)
    writer.write_c_string("19794_window_additive_19794_2")
    writer.write(0, 1)
    return encode_manifest_raw(writer.finish())


def stream(manifest):
    bits = _encode_network_message(4, b"\x08\x7b")
    bits.extend(_encode_network_message(8, field(1, b"de_nuke") + field(8, manifest) + b"\x48\x01"))
    bits.extend(_encode_network_message(99, b"unchanged opaque message"))
    return bits.tobytes()


def demo():
    manifest = blob()
    net = stream(manifest)
    packet = field(3, net) + b"\x20\x17"
    payloads = [(7 | 64, 0, packet), (13 | 64, 2, field(1, b"snapshot untouched") + field(2, packet)),
                (15 | 64, 4, field(3, net) + field(3, _encode_network_message(4, b"\x08\x07").tobytes())),
                (2, 5, b"opaque FileInfo frame")]
    data = bytearray(b"PBDEMS2\0" + bytes(8))
    offsets = []
    for command, tick, payload in payloads:
        offsets.append(len(data))
        compressed = bytes(cramjam.snappy.compress_raw(payload)) if command & 64 else payload
        data.extend(encvar(command) + encvar(tick) + encvar(len(compressed)) + compressed)
    struct.pack_into("<II", data, 8, offsets[3], offsets[2])
    return bytes(data), manifest


class ManifestRepairTests(unittest.TestCase):
    def test_inventory_includes_end_of_file_spawn_groups_and_checkpoints(self):
        original,_=demo();rows=manifest_inventory(original)
        self.assertEqual([r['command'] for r in rows],[7,13,15])
        self.assertTrue(all(r['paths']==[OLD] for r in rows))

    def test_repairs_every_copy_and_preserves_other_frames_and_messages(self):
        original, manifest = demo()
        result, report = repair(original, {OLD: NEW}, digest(original), digest(manifest))
        self.assertEqual(len(report["manifest_receipts"]), 3)
        self.assertEqual(report["changed_frames"], [0, 1, 2])
        before, after = list(frames(original)), list(frames(result))
        self.assertEqual(before[-1][4], after[-1][4])
        for index in range(3):
            decoded = bytes(cramjam.snappy.decompress_raw(after[index][3]))
            if index == 0:
                net = next(value for number, _, value, _ in fields(decoded) if number == 3)
            elif index == 1:
                packet = next(value for number, _, value, _ in fields(decoded) if number == 2)
                self.assertEqual(next(value for number, _, value, _ in fields(decoded) if number == 1), b"snapshot untouched")
                net = next(value for number, _, value, _ in fields(packet) if number == 3)
            else:
                net = next(value for number, _, value, _ in fields(decoded) if number == 3)
            parsed = list(messages(net))
            self.assertEqual([(typ, body) for typ, body, *_ in parsed if typ != 8],
                             [(4, b"\x08\x7b"), (99, b"unchanged opaque message")])
            load = next(body for typ, body, *_ in parsed if typ == 8)
            rewritten = next(value for number, _, value, _ in fields(load) if number == 8)
            self.assertEqual(decode_manifest(rewritten).paths(), [NEW])
            self.assertEqual(next(value for number, _, value, _ in fields(load) if number == 9), 1)
        self.assertEqual(struct.unpack_from("<II", result, 8), (after[3][0], after[2][0]))
        self.assertFalse(report["native_resolution_accepted"])

    def test_wrong_source_or_blob_pin_fails_before_any_result(self):
        original, manifest = demo()
        for source_pin, manifest_pin in (("0" * 64, digest(manifest)), (digest(original), "0" * 64)):
            with self.assertRaisesRegex(ValueError, "pin mismatch"):
                repair(original, {OLD: NEW}, source_pin, manifest_pin)

    def test_partial_mapping_is_rejected(self):
        original, manifest = demo()
        with self.assertRaisesRegex(ValueError, "part of"):
            repair(original, {OLD: NEW, "not/present.vmdl": "also/not.vmdl"}, digest(original), digest(manifest))

    def test_removal_roundtrips_and_relocates_header(self):
        original, manifest = demo()
        result, report = repair(original, {}, digest(original), digest(manifest), remove=[OLD])
        self.assertEqual(report['changed_frames'], [0, 1, 2])
        self.assertTrue(all(row['paths'] == [] for row in manifest_inventory(result)))
        after = list(frames(result))
        self.assertEqual(list(frames(original))[-1][4], after[-1][4])
        self.assertEqual(struct.unpack_from('<II', result, 8), (after[3][0], after[2][0]))
        self.assertTrue(all(r['removed_paths'] == [OLD] for r in report['manifest_receipts']))

    def test_can_register_counterpart_and_preserve_original_order(self):
        original, manifest = demo()
        target = 'agents/models/tm_phoenix/tm_phoenix.vmdl'
        result, report = repair(original, {OLD: target}, digest(original), digest(manifest),
                                retain_originals=True)
        rows = manifest_inventory(result)
        self.assertEqual([row['paths'] for row in rows], [[OLD, target]] * 3)
        self.assertEqual([row['appended_paths'] for row in report['manifest_receipts']], [[target]] * 3)
        self.assertTrue(all(row['replaced_records'] == 0 for row in report['manifest_receipts']))

    def test_no_matching_mapping_cannot_claim_success(self):
        original, manifest = demo()
        with self.assertRaisesRegex(ValueError, "no pinned target"):
            repair(original, {"other/path.vmdl": "new/path.vmdl"}, digest(original), digest(manifest))

    def test_invalid_header_pointer_is_rejected(self):
        original, manifest = demo()
        broken = bytearray(original)
        struct.pack_into("<I", broken, 8, 17)
        with self.assertRaisesRegex(ValueError, "header offset"):
            repair(bytes(broken), {OLD: NEW}, digest(broken), digest(manifest))

    def test_wrong_header_frame_kind_is_rejected(self):
        original, manifest = demo()
        broken = bytearray(original)
        struct.pack_into("<I", broken, 8, list(frames(original))[1][0])
        with self.assertRaisesRegex(ValueError, "header offset"):
            repair(bytes(broken), {OLD: NEW}, digest(broken), digest(manifest))

    def test_wrong_wire_packet_data_is_rejected(self):
        original, manifest = demo()
        bad_packet = b"\x18\x01"  # field3 varint, not packet bytes
        frame = encvar(7) + encvar(0) + encvar(len(bad_packet)) + bad_packet
        rows = list(frames(original))
        broken = original[:16] + frame + original[rows[1][0]:]
        # Zero header pointers to focus this test on wrong-wire packet handling.
        broken = broken[:8] + bytes(8) + broken[16:]
        with self.assertRaisesRegex(ValueError, "ambiguous demo packet"):
            repair(broken, {OLD: NEW}, digest(broken), digest(manifest))


if __name__ == "__main__":
    unittest.main()

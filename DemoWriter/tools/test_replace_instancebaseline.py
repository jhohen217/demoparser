import hashlib
import struct
import sys
import unittest
from pathlib import Path

import cramjam
from bitarray import bitarray

sys.path.insert(0, str(Path(__file__).parent))
import replace_instancebaseline as tool
from restore_probe import encvar, fields, frames, messages


def pbytes(tag, value):
    return encvar(tag * 8 + 2) + encvar(len(value)) + value


def pvarint(tag, value):
    return encvar(tag * 8) + encvar(value)


def snapshot(key, baseline, extra=b""):
    entry = pbytes(1, key) + pbytes(2, baseline) + extra
    table = pbytes(1, b"instancebaseline") + pbytes(2, entry)
    return pbytes(1, table)


def frame(command, tick, payload):
    return encvar(command) + encvar(tick) + encvar(len(payload)) + payload


def build_demo(frame_rows, header_targets=(0, 0)):
    output = bytearray(b"PBDEMS2\0" + b"\0" * 8)
    starts = []
    for command, tick, payload in frame_rows:
        starts.append(len(output))
        output.extend(frame(command, tick, payload))
    for field, target_index in zip((8, 12), header_targets):
        if target_index is not None:
            struct.pack_into("<I", output, field, starts[target_index])
    return bytes(output), starts


def encode_message(message_type, body):
    return tool._encode_network_message(message_type, body)


def make_create_table(key, baseline, *, compressed_outer=True, varbit=True, fixed=False, flags=1):
    fmt = tool.TableFormat(fixed=fixed, size_bits=len(baseline) * 8 if fixed else 0,
                           flags=flags, varbit=varbit)
    if fixed:
        entries = [
            tool.Entry(0, b"alpha", baseline, len(baseline) * 8, False),
            tool.Entry(1, key, baseline, len(baseline) * 8, False),
            tool.Entry(3, b"omega", baseline, len(baseline) * 8, False),
        ]
    else:
        entries = [
            tool.Entry(0, b"alpha", b"alpha-user-data", len(b"alpha-user-data") * 8, bool(flags & 1)),
            tool.Entry(1, key, baseline, len(baseline) * 8, False),
            tool.Entry(3, b"omega", b"omega-user-data" * 3, len(b"omega-user-data" * 3) * 8, False),
        ]
    encoded = tool.encode_entries(fmt, entries)
    body_data = bytes(cramjam.snappy.compress_raw(encoded)) if compressed_outer else encoded
    body = (
        pbytes(1, b"instancebaseline")
        + pvarint(2, len(entries))
        + pvarint(3, int(fixed))
        + pvarint(5, fmt.size_bits)
        + pvarint(6, fmt.flags)
        + pbytes(7, body_data)
        + (pvarint(8, len(encoded)) if compressed_outer else b"")
        + pvarint(9, int(compressed_outer))
        + pvarint(10, int(varbit))
    )
    return body, entries, fmt


def create_packet_stream(class_key=b"77", baseline=b"old-baseline-value", *, update=False):
    create, entries, fmt = make_create_table(class_key, baseline)
    stream = bitarray(endian="little")
    stream.extend(encode_message(40, pbytes(1, b"unrelated-message")))
    stream.extend(encode_message(44, create))
    if update:
        stream.extend(encode_message(45, pvarint(1, 0) + pvarint(2, 1) + pbytes(3, b"x")))
    stream.extend(encode_message(126, pbytes(1, b"trailing-opaque-message")))
    return stream.tobytes(), entries, fmt


def target_values_from_snapshot(raw, key):
    return tool._snapshot_target_values(raw, key)


class ReplaceInstanceBaselineTests(unittest.TestCase):
    def test_replaces_all_snapshot_and_network_copies_and_relocates_header_offsets(self):
        old = b"old-baseline-value"
        replacement = b"replacement baseline with a different length" * 3
        stream, original_entries, fmt = create_packet_stream(b"77", old)
        packet_wrapper = pbytes(3, stream)
        full_packet = pbytes(1, snapshot(b"77", old, pvarint(4, 9))) + pbytes(2, packet_wrapper)
        source, old_starts = build_demo(
            [(6, 0xFFFFFFFF, snapshot(b"77", old, pvarint(4, 7))),
             (13, 0, full_packet), (2, 50, b"tail")],
            header_targets=(1, 2),
        )

        output, report = tool.build(source, "77", replacement, tool.sha256(old))

        self.assertEqual(report["total_copies_replaced"], 3)
        self.assertEqual(report["snapshot_copies_replaced"], 2)
        self.assertEqual(report["network_create_copies_replaced"], 1)
        self.assertNotEqual(output, source)
        new_frames = list(frames(output))
        self.assertEqual(len(new_frames), 3)
        self.assertEqual(struct.unpack_from("<I", output, 8)[0], new_frames[1][0])
        self.assertEqual(struct.unpack_from("<I", output, 12)[0], new_frames[2][0])
        self.assertNotEqual(old_starts[2], new_frames[2][0])

        snapshot_frame = new_frames[0]
        snapshot_payload = bytes(cramjam.snappy.decompress_raw(snapshot_frame[3])) if snapshot_frame[1] & 64 else snapshot_frame[3]
        self.assertEqual(target_values_from_snapshot(snapshot_payload, b"77"), [replacement])
        full_frame = new_frames[1]
        full_payload = bytes(cramjam.snappy.decompress_raw(full_frame[3])) if full_frame[1] & 64 else full_frame[3]
        full_snap = next(value for tag, wire, value, _ in fields(full_payload) if tag == 1 and wire == 2)
        self.assertEqual(target_values_from_snapshot(full_snap, b"77"), [replacement])
        packet = next(value for tag, wire, value, _ in fields(full_payload) if tag == 2 and wire == 2)
        stream_out = next(value for tag, wire, value, _ in fields(packet) if tag == 3 and wire == 2)
        messages_before = list(messages(stream))
        messages_after = list(messages(stream_out))
        self.assertEqual([row[0] for row in messages_before], [row[0] for row in messages_after])
        self.assertEqual(messages_before[0][2], messages_after[0][2])
        self.assertEqual(messages_before[2][2], messages_after[2][2])

        create_out = messages_after[1][1]
        fmt_out, count, data_out, compressed, size = tool._format(create_out)
        self.assertTrue(compressed)
        self.assertEqual(size, len(data_out))
        decoded = tool.decode_entries(fmt_out, data_out, count)
        self.assertEqual([row.index for row in decoded], [row.index for row in original_entries])
        self.assertEqual([row.key for row in decoded], [row.key for row in original_entries])
        self.assertEqual([row.value for row in decoded], [b"alpha-user-data", replacement, b"omega-user-data" * 3])

    def test_create_string_table_preserves_non_data_protobuf_fields_and_order(self):
        old = b"short baseline"
        replacement = b"a longer baseline payload"
        body, _entries, _fmt = make_create_table(b"77", old, compressed_outer=True, varbit=True)
        source, _ = build_demo([(8, 0, pbytes(3, encode_message(44, body).tobytes()))])
        output, report = tool.build(source, "77", replacement, tool.sha256(old))
        frame_out = list(frames(output))[0]
        packet = next(value for tag, wire, value, _ in fields(frame_out[3]) if tag == 3 and wire == 2)
        create_after = list(messages(packet))[0][1]
        before_fields = list(fields(body))
        after_fields = list(fields(create_after))
        self.assertEqual([row[0] for row in before_fields], [row[0] for row in after_fields])
        for before, after in zip(before_fields, after_fields):
            if before[0] not in (7, 8):
                self.assertEqual(before[3], after[3])
        self.assertEqual(report["network_create_copies_replaced"], 1)

    def test_variable_table_17_bit_byte_counts_and_no_compression_flag(self):
        old = b"baseline-old"
        replacement = b"new baseline with changed byte count"
        body, _entries, _fmt = make_create_table(
            b"77", old, compressed_outer=False, varbit=False, flags=0
        )
        stream = bitarray(endian="little")
        stream.extend(encode_message(44, body))
        source, _ = build_demo([(7, 0, pbytes(3, stream.tobytes()))])
        output, report = tool.build(source, "77", replacement, tool.sha256(old))
        packet = next(value for tag, wire, value, _ in fields(list(frames(output))[0][3]) if tag == 3 and wire == 2)
        create_after = list(messages(packet))[0][1]
        fmt, count, data, compressed, _size = tool._format(create_after)
        self.assertFalse(compressed)
        rows = tool.decode_entries(fmt, data, count)
        self.assertEqual(rows[1].value, replacement)
        self.assertEqual(report["network_create_copies_replaced"], 1)

    def test_old_sha_guard_fails_before_output_or_report_creation(self):
        source, _ = build_demo([(6, 0, snapshot(b"77", b"old"))])
        with self.assertRaisesRegex(tool.BaselineReplacementError, "old baseline SHA-256 mismatch"):
            tool.build(source, "77", b"new", "0" * 64)

    def test_inconsistent_copies_fail_closed(self):
        source, _ = build_demo([(6, 0, snapshot(b"77", b"old")),
                                (6, 1, snapshot(b"77", b"different"))])
        with self.assertRaisesRegex(tool.BaselineReplacementError, "inconsistent copies"):
            tool.build(source, "77", b"new", tool.sha256(b"old"))

    def test_missing_exact_key_fails_closed(self):
        source, _ = build_demo([(6, 0, snapshot(b"77:9", b"old"))])
        with self.assertRaisesRegex(tool.BaselineReplacementError, "no instancebaseline entry"):
            tool.build(source, "77", b"new", tool.sha256(b"old"))

    def test_update_to_instancebaseline_is_rejected(self):
        old = b"old-baseline-value"
        stream, _entries, _fmt = create_packet_stream(b"77", old, update=True)
        source, _ = build_demo([(8, 0, pbytes(3, stream))])
        with self.assertRaisesRegex(tool.BaselineReplacementError, "updates are unsupported"):
            tool.build(source, "77", b"replacement", tool.sha256(old))

    def test_fixed_size_table_rejects_changed_baseline_length(self):
        old = b"old"
        body, _entries, _fmt = make_create_table(b"77", old, fixed=True)
        stream = bitarray(endian="little")
        stream.extend(encode_message(44, body))
        source, _ = build_demo([(8, 0, pbytes(3, stream.tobytes()))])
        with self.assertRaisesRegex(tool.BaselineReplacementError, "fixed-size entry"):
            tool.build(source, "77", b"longer replacement", tool.sha256(old))

    def test_create_new_output_refuses_to_overwrite(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing.dem"
            path.write_bytes(b"owner data")
            with self.assertRaisesRegex(tool.BaselineReplacementError, "overwrite"):
                tool.write_create_new(path, b"replacement")
            self.assertEqual(path.read_bytes(), b"owner data")


if __name__ == "__main__":
    unittest.main()

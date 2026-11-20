"""Exercise replay ordering, retained keys and refusal for unknown keys."""
import types
import unittest
from unittest.mock import patch

from . import audit_network_baseline_updates_v1 as audit


class ReplayTests(unittest.TestCase):
    def run_replay(self, create_entries, updates, **options):
        fmt = object()
        messages = [(44, b'create')] + [(45, bytes([i])) for i in range(len(updates))]
        def one(raw, tag, wire, **kwargs):
            if raw == b'packet' and tag == 3:
                return b'stream'
            if raw != b'packet' and tag == 1:
                return 0
            if raw != b'packet' and tag == 2:
                return 1
            if raw != b'packet' and tag == 3:
                return raw
            return None
        def entries(_fmt, data, _count):
            return create_entries if data == b'create-data' else [updates[data[0]]]
        with patch.object(audit.b, 'frames', return_value=[(0, 7, 42, b'packet', b'')]), \
             patch.object(audit.b, '_one', side_effect=one), \
             patch.object(audit.b, 'messages', return_value=messages), \
             patch.object(audit.b, '_text_field', return_value=audit.b.TABLE_NAME), \
             patch.object(audit.b, '_format', return_value=(fmt, len(create_entries), b'create-data', False, None)), \
             patch.object(audit.b, 'decode_entries', side_effect=entries):
            return audit.replay(b'fake', **options)

    def test_update_retains_key_and_value_when_omitted(self):
        entry = types.SimpleNamespace(index=0, key=b'189', value=b'old')
        first = types.SimpleNamespace(index=0, key=None, value=b'new')
        second = types.SimpleNamespace(index=0, key=None, value=None)
        events, values = self.run_replay([entry], [first, second])
        self.assertEqual([x['key'] for x in events], ['189', '189'])
        self.assertEqual([values[0], values[1]], [b'new', b'new'])
        self.assertEqual([x['value_updated'] for x in events], [True, False])

    def test_new_index_requires_explicit_key(self):
        event = types.SimpleNamespace(index=5, key=None, value=b'bytes')
        with self.assertRaisesRegex(ValueError, 'no known key'):
            self.run_replay([], [event])

    def test_new_index_with_key_is_accepted(self):
        event = types.SimpleNamespace(index=5, key=b'0', value=b'bytes')
        events, values = self.run_replay([], [event])
        self.assertEqual(events[0]['key'], '0')
        self.assertEqual(values[0], b'bytes')

    def test_physical_update_observer_uses_the_inherited_key_and_skips_omitted_values(self):
        entry = types.SimpleNamespace(index=0, key=b'189', value=b'old')
        new = types.SimpleNamespace(index=0, key=None, value=b'new')
        inherited = types.SimpleNamespace(index=0, key=None, value=None)
        writes = []

        def observe(frame, message, body, fmt, position, key, row):
            writes.append((frame, message, body, position, key, row))

        _, values = self.run_replay([entry], [new, inherited], observe_update=observe)
        self.assertEqual(writes, [(0, 1, b'\0', 0, b'189', new)])
        self.assertEqual(values, {0: b'new', 1: b'new'})


if __name__ == '__main__':
    unittest.main()

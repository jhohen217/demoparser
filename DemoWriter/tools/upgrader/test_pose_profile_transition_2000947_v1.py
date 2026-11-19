import unittest

from .port.audit_pose_profile_transition_2000947_v1 import span_record


class SpanAssociationTests(unittest.TestCase):
    def test_module_is_inherited_into_instruction_lists(self):
        module = dict(path='D:/game/client.dll')
        rows = list(span_record(dict(client=module, functions=[dict(instructions=[dict(rva='0x20', bytes='c3')])])) )
        self.assertEqual(rows, [('.functions[0].instructions[0]', module, 32, b'\xc3')])

    def test_each_module_entry_overrides_its_parent(self):
        client, server = dict(path='D:/game/client.dll'), dict(path='D:/game/server.dll')
        rows = list(span_record(dict(client=client, modules=[dict(module=server, spans=[dict(rva=64, bytes='90')])])) )
        self.assertEqual(rows[0][1], server)

    def test_ambiguous_module_is_not_guessed(self):
        row = dict(client=dict(path='D:/game/client.dll'), server=dict(path='D:/game/server.dll'), rva=16, bytes='c3')
        self.assertIsNone(list(span_record(row))[0][1])

    def test_no_module_is_not_assumed_to_be_client(self):
        self.assertIsNone(list(span_record(dict(rva=16, bytes='c3')))[0][1])


if __name__ == '__main__':
    unittest.main()

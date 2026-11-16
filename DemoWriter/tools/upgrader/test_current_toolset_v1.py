import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import external_cs2_upgrader_v1 as route
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import NAMES, Toolset


class CurrentToolsetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='test-current-tools-', dir=io.SCRATCH)
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.profile = self.directory / 'tools.json'
        self.declaration = dict(schema='upgrader-toolset.v1', source_commit='a' * 40, tools={})
        for name in NAMES:
            path = self.directory / (name + '.exe')
            payload = ('fixture:' + name).encode()
            path.write_bytes(payload)
            self.declaration['tools'][name] = dict(path=path.relative_to(io.ROOT).as_posix(),
                sha256=hashlib.sha256(payload).hexdigest().upper())
        self.save()

    def save(self):
        self.profile.write_text(json.dumps(self.declaration), encoding='utf8')

    def test_selects_complete_build_and_records_each_binary(self):
        tools = Toolset(self.profile)
        self.assertEqual(set(tools.receipt()['tools']), NAMES)
        self.assertEqual(tools.receipt()['source_commit'], 'a' * 40)
        for name in NAMES:
            self.assertEqual(tools.tool(name), self.directory / (name + '.exe'))
        tools.check_unchanged()

    def test_rejects_changed_helper_even_when_writer_is_intact(self):
        (self.directory / 'audit-entity-fields.exe').write_bytes(b'different build')
        with self.assertRaisesRegex(ValueError, 'Tool differs.*audit-entity-fields'):
            Toolset(self.profile)

    def test_rejects_incomplete_or_extra_tool_sets(self):
        self.declaration['tools'].pop('inspect-entity-events')
        self.save()
        with self.assertRaisesRegex(ValueError, 'Complete five-tool'):
            Toolset(self.profile)
        self.declaration['tools']['unreviewed'] = {}
        self.save()
        with self.assertRaisesRegex(ValueError, 'Complete five-tool'):
            Toolset(self.profile)

    def test_rejects_traversal_and_wrong_executable_name(self):
        entry = self.declaration['tools']['demo-writer']
        for path in ['../demo-writer.exe', 'C:/demo-writer.exe', 'DemoWriter/other.exe']:
            with self.subTest(path=path):
                entry['path'] = path
                self.save()
                with self.assertRaisesRegex(ValueError, 'Relative named tool'):
                    Toolset(self.profile)

    def test_rechecks_all_tools_and_profile_after_work(self):
        tools = Toolset(self.profile)
        path = self.directory / 'schedule-entity-fields.exe'
        original = path.read_bytes()
        path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Tool changed.*schedule-entity-fields'):
            tools.check_unchanged()
        path.write_bytes(original)
        self.profile.write_text(self.profile.read_text() + '\n', encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'profile changed'):
            tools.check_unchanged()

    def test_unavailable_build_stops_before_converter_or_output_creation(self):
        source = self.directory / 'source.dem'
        source.write_bytes(b'original source')
        exe = self.directory / 'converter.exe'
        exe.write_bytes(b'converter fixture')
        output = self.directory / 'output'
        with patch.object(route, 'EXE_SHA', hashlib.sha256(exe.read_bytes()).hexdigest().upper()), \
                patch.object(route, 'Toolset', side_effect=ValueError('reviewed build unavailable')), \
                patch.object(route.subprocess, 'run') as execute:
            with self.assertRaisesRegex(ValueError, 'reviewed build unavailable'):
                route.main([str(source), '--exe', str(exe), '--out', str(output)])
        execute.assert_not_called()
        self.assertFalse(output.exists())
        self.assertEqual(source.read_bytes(), b'original source')


if __name__ == '__main__':
    unittest.main()

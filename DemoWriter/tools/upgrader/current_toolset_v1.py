"""Select the reviewed five-tool build used by the current conversion route."""
from pathlib import Path
import re

from .current_capture_2000938 import destination_dockcase_v1 as io


NAMES = frozenset(('demo-writer', 'schedule-entity-fields', 'audit-entity-fields',
                   'audit-typed-resource-handles', 'inspect-entity-events'))
DEFAULT_PROFILE = Path(__file__).parent / 'profiles/upgrader_tools_50814862.json'


class Toolset:
    def __init__(self, profile=DEFAULT_PROFILE):
        self.profile, declaration = io.document(profile)
        io.require(declaration['schema'] == 'upgrader-toolset.v1', 'Reviewed upgrader toolset required')
        self.source_commit = declaration['source_commit']
        io.require(isinstance(self.source_commit, str) and re.fullmatch(r'[0-9a-f]{40}', self.source_commit),
                   'Exact tool source commit required')
        entries = declaration['tools']
        io.require(type(entries) is dict and set(entries) == NAMES, 'Complete five-tool set required')
        self._paths, self._references = {}, {}
        for name in sorted(NAMES):
            entry = entries[name]
            relative = Path(entry['path'])
            io.require(not relative.is_absolute() and not relative.drive and '..' not in relative.parts and
                       relative.name == name + '.exe', 'Relative named tool path required')
            digest = entry['sha256']
            io.require(isinstance(digest, str) and re.fullmatch(r'[0-9A-F]{64}', digest),
                       'Exact tool SHA-256 required')
            path = io.ROOT / relative
            actual = io.pin(path)
            io.require(actual['sha256'] == digest, 'Tool differs from reviewed build: ' + name)
            self._paths[name], self._references[name] = path, actual

    def tool(self, name):
        return self._paths[name]

    def receipt(self):
        return dict(profile=dict(self.profile), source_commit=self.source_commit,
                    tools={name: dict(ref) for name, ref in self._references.items()})

    def check_unchanged(self):
        io.require(io.pin(self.profile['path']) == self.profile, 'Toolset profile changed during conversion')
        for name, ref in self._references.items():
            io.require(io.pin(self._paths[name]) == ref, 'Tool changed during conversion: ' + name)

from pathlib import Path
import unittest
from unittest.mock import patch

from . import reapply_verified_body_chain_v1 as replay


class BodyChainTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(path='source.dem', bytes=10, sha256='A'*64)
        self.parent = dict(path='parent.dem', bytes=20, sha256='B'*64)
        tool, digest, _ = replay.OPERATIONS['body-recipes']
        self.tool = dict(path=tool, sha256=digest, bytes=50)
        self.schedule = dict(path='schedule.json', bytes=77, sha256='D'*64)
        self.output = dict(bytes=80, sha256='C'*64)
        self.chain = dict(schema=replay.SCHEMA, source=replay.identity(self.source),
                          receiver=replay.identity(self.parent), output=self.output,
                          steps=[dict(operation='body-recipes', input=replay.identity(self.parent),
                                      output=self.output, tool=self.tool, schedule=self.schedule)])

    def steps(self, source=None, receiver=None, *, schedule_receiver=None):
        def pinned(path):
            return {Path(ref['path']): ref for ref in (self.tool, self.schedule)}[Path(path)]
        with patch.object(replay.io, 'pin', side_effect=pinned), patch.object(
            replay, 'read_retained', return_value=dict(base_demo_sha256=schedule_receiver or self.parent['sha256'])
        ):
            return list(replay.checked_steps(self.chain, source or self.source, receiver or self.parent))

    def test_accepts_identical_receiver_at_another_path(self):
        self.assertEqual(self.steps(receiver=dict(self.parent, path='other.dem')),
                         [(self.chain['steps'][0], ())])

    def test_refuses_unrelated_receiver_before_writers(self):
        with self.assertRaisesRegex(ValueError, 'exact original source and receiver'):
            self.steps(receiver=dict(self.parent, sha256='D'*64))

    def test_refuses_recipe_schedule_for_another_receiver(self):
        with self.assertRaisesRegex(ValueError, 'different receiver'):
            self.steps(schedule_receiver='E'*64)

    def test_refuses_chain_whose_final_hash_differs(self):
        self.chain['output'] = dict(self.output, sha256='E'*64)
        with self.assertRaisesRegex(ValueError, 'Last body stage'):
            self.steps()

    def test_refuses_other_executable_even_with_matching_instance_ref(self):
        self.tool['sha256'] = 'F'*64
        with self.assertRaisesRegex(ValueError, 'Reviewed body writer'):
            self.steps()

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from tools.weapon_zoo import run_awp_owner_body_restore_diagnostic_14188_v2 as run


PLAN = run.REPORTS / 'two-tick-geometry-cpu-checkpoint-v1/awp-owner-body-restore-v8-plan.json'
PLAN_SHA = 'CB4206111A5A901F4D283073D0939CB0E156E3BE026D2083DD0856A75A85611B'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


class OwnerBodyRestoreV8Tests(unittest.TestCase):
    def test_saved_plan_reprepares_exactly_without_creating_output(self):
        self.assertEqual(sha(PLAN), PLAN_SHA)
        saved = json.loads(PLAN.read_text(encoding='utf-8'))
        out = Path(saved['output_root'])
        self.assertFalse(out.exists())
        previous = run.base.STARTUP
        with run.installed():
            self.assertEqual(run.base.STARTUP, run.STARTUP_PATH)
            reproduced = run.base.make_plan(PLAN, saved['output_root'])
        self.assertEqual(run.base.STARTUP, previous)
        self.assertEqual(reproduced, saved)
        self.assertFalse(out.exists())

    def test_plan_pins_new_startup_and_preserves_v7_failure_ancestry(self):
        plan = json.loads(PLAN.read_text(encoding='utf-8'))
        inputs = plan['inputs']
        self.assertEqual(inputs[str(run.STARTUP_PATH.resolve())], run.STARTUP_SHA)
        ancestry = plan['v7_failed_startup_ancestry']
        self.assertEqual(ancestry['runner_sha256'], run.V7_SHA)
        self.assertEqual(ancestry['plan_sha256'], run.V7_PLAN_SHA)
        self.assertEqual(ancestry['terminal_fence_sha256'], run.V7_TERMINAL_FENCE_SHA)
        self.assertEqual(sha(Path(ancestry['partial_evidence'])), ancestry['partial_evidence_sha256'])
        self.assertEqual(sha(Path(ancestry['command_00001'])), ancestry['command_00001_sha256'])
        self.assertEqual(sha(Path(ancestry['command_00002'])), ancestry['command_00002_sha256'])
        self.assertIn('without claiming that batch paused playback', ancestry['failure_scope'])
        first_command = json.loads(Path(ancestry['command_00001']).read_text(encoding='utf-8'))
        second_command = json.loads(Path(ancestry['command_00002']).read_text(encoding='utf-8'))
        self.assertEqual(first_command['commands'], ['demo_timescale 1', 'demo_pause'])
        self.assertEqual(first_command['reply'], '')
        self.assertEqual(second_command['commands'], ['demo_marktick'])

    def test_plan_keeps_read_only_diagnostic_scope(self):
        plan = json.loads(PLAN.read_text(encoding='utf-8'))
        self.assertFalse(plan['acceptance'])
        contract = plan['capture_contract']
        self.assertFalse(contract['physical_acceptance'])
        self.assertEqual(contract['startup_cursor_range'], [0, 600])
        self.assertFalse(contract['startup_public_tick_delta_assumed'])
        self.assertIn('no pause toggle, resume, or reload', contract['startup_protocol'])
        self.assertEqual([row['public_tick'] for row in plan['cases']], [1548, 1702])


if __name__ == '__main__':
    unittest.main()

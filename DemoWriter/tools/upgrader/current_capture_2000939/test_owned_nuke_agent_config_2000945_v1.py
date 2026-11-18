import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import owned_nuke_agent_config_2000945_v1 as config


class MapSettingsOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=config.io.SCRATCH,prefix='map-agent-settings-test-')
        self.root=Path(self.temp.name).resolve()
        self.assertTrue(self.root.is_relative_to(config.io.SCRATCH.resolve()))
        config.io.ordinary_path(self.root,(config.io.SCRATCH,))
        self.addCleanup(self.temp.cleanup)
        game=self.root/'game';(game/'csgo').mkdir(parents=True)
        self.target=game/'csgo/gamemodes_server.txt'
        for context in (patch.object(config,'CONFIG',self.target),patch.object(config.io,'GAME',game),
                        patch.object(config,'no_client')):
            context.start();self.addCleanup(context.stop)

    def test_existing_settings_are_never_overwritten(self):
        self.target.write_bytes(b'user settings')
        with self.assertRaisesRegex(ValueError,'Preserve existing'):
            with config.installed(self.root/'capture'):
                self.fail('An existing configuration was admitted')
        self.assertEqual(self.target.read_bytes(),b'user settings')

    def test_owned_settings_are_retired_when_capture_raises(self):
        with self.assertRaisesRegex(RuntimeError,'capture failed'):
            with config.installed(self.root/'capture'):
                self.assertEqual(self.target.read_bytes(),config.CONTENT)
                raise RuntimeError('capture failed')
        self.assertFalse(self.target.exists())
        self.assertTrue(json.loads((self.root/'capture/restoration.json').read_text())['restored'])

    def test_changed_settings_are_preserved(self):
        with self.assertRaisesRegex(ValueError,'must be preserved'):
            with config.installed(self.root/'capture'):
                self.target.write_bytes(b'user replacement')
        self.assertEqual(self.target.read_bytes(),b'user replacement')
        self.assertFalse(json.loads((self.root/'capture/restoration.json').read_text())['restored'])


if __name__=='__main__':
    unittest.main()

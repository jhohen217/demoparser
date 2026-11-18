import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import owned_nuke_base_config_2000946_v1 as config


class ModelListScopeTests(unittest.TestCase):
    def source(self):
        models=b' '.join(b'"'+name+b'" ""'for name in (b'tm_phoenix',b'tm_phoenix_variantA',
            b'tm_phoenix_variantB',b'tm_phoenix_variantC',b'tm_phoenix_variantD'))
        return b'"GameModes.txt" { "maps" { "de_nuke" { "t_models" { '+models+b' } "ct_models" { "ctm_swat" "" } } "other_map" { "value" "keep" } } }'

    def test_only_one_map_model_list_changes(self):
        raw=self.source();changed=config.replace_nuke_models(raw)
        self.assertIn(b'"tm_balkan_variantg" ""',changed)
        self.assertNotIn(b'tm_phoenix',changed)
        self.assertTrue(changed.endswith(b' "ct_models" { "ctm_swat" "" } } "other_map" { "value" "keep" } } }'))

    def test_duplicate_or_unexpected_models_refused(self):
        for raw in (self.source()+self.source(),self.source().replace(b'tm_phoenix_variantD',b'unknown_model')):
            with self.subTest(raw=raw),self.assertRaises(ValueError):config.replace_nuke_models(raw)


class MapSettingsOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=config.io.SCRATCH,prefix='map-agent-settings-test-')
        self.root=Path(self.temp.name).resolve()
        self.assertTrue(self.root.is_relative_to(config.io.SCRATCH.resolve()))
        config.io.ordinary_path(self.root,(config.io.SCRATCH,))
        self.addCleanup(self.temp.cleanup)
        game=self.root/'game';(game/'csgo').mkdir(parents=True)
        self.target=game/'csgo/gamemodes.txt'
        self.content=b'owned fixture settings'
        for context in (patch.object(config,'stock_replacement',return_value=(self.content,{})),patch.object(config,'CONFIG',self.target),patch.object(config.io,'GAME',game),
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
                self.assertEqual(self.target.read_bytes(),self.content)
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

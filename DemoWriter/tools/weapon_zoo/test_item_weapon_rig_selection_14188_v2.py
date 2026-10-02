"""Reject ambiguous or cyclic item sources before assigning a model/skeleton."""
import unittest
from qualify_item_weapon_rigs_14188_v2 import kv, one, selected_item


def game(extra_item='', extra_prefab='', ancestry=''):
    return one(kv('"items_game" { "items" { "9" { "name" "weapon_awp" "prefab" "awp" '
                  + extra_item + ' } } "prefabs" { "awp" { "model_player" "awp.vmdl" '
                  '"model_world" "awp.vmdl" ' + extra_prefab + ancestry + ' } } }'), 'items_game')


class Tests(unittest.TestCase):
    def test_unambiguous_item_overrides_inherited_model(self):
        source = game('"model_player" "variant.vmdl" "model_world" "variant.vmdl"')
        definition, model = selected_item(source, 9)
        self.assertEqual(model, 'variant.vmdl')
        self.assertEqual(definition['name'], 'weapon_awp')

    def test_duplicate_item_and_prefab_selection_keys_rejected(self):
        for key in ('name', 'prefab'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'duplicate selection'):
                selected_item(game(f'"{key}" "second"'), 9)
        for key in ('model_player', 'model_world'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'duplicate selection'):
                selected_item(game(extra_prefab=f'"{key}" "second.vmdl"'), 9)

    def test_recursive_prefab_cycle_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Cyclic prefab'):
            selected_item(game(ancestry='"prefab" "awp"'), 9)

    def test_player_world_disagreement_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Ambiguous player/world'):
            selected_item(game('"model_player" "different.vmdl"'), 9)


if __name__ == '__main__':
    unittest.main()

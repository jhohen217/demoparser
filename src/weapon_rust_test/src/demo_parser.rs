use crate::data_types::{ParserConfig, WeaponSkinData};
use crate::skin_data::{PAINT_KITS, WEAPON_DEFS};
use ahash::AHashMap;
use anyhow::{anyhow, Result};
use parser::first_pass::parser_settings::{create_mmap, ParserInputs};
use parser::parse_demo::Parser;
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use parser::second_pass::variants::VarVec;
use std::collections::HashSet;

pub struct WeaponSkinParser {
    config: ParserConfig,
}

impl WeaponSkinParser {
    pub fn new(config: ParserConfig) -> Self {
        Self { config }
    }

    pub fn parse_weapon_skins(&self) -> Result<HashSet<WeaponSkinData>> {
        println!("Parsing demo: {}", self.config.demo_path);

        let mmap = create_mmap(self.config.demo_path.clone())
            .map_err(|e| anyhow!("Failed to create memory map: {}", e))?;
        let huf = create_huffman_lookup_table();

        let wanted_props = vec![
            "m_iItemDefinitionIndex".to_string(),
            "m_nFallbackPaintKit".to_string(),
            "m_nFallbackSeed".to_string(),
            "m_flFallbackWear".to_string(),
            "m_iItemID".to_string(),
            "m_AttributeManager.m_Item.m_iItemDefinitionIndex".to_string(),
            "m_AttributeManager.m_Item.m_nFallbackPaintKit".to_string(),
            "m_AttributeManager.m_Item.m_nFallbackSeed".to_string(),
            "m_AttributeManager.m_Item.m_flFallbackWear".to_string(),
            "m_AttributeManager.m_Item.m_iItemID".to_string(),
            "m_AttributeManager.m_Item.m_AttributeList.*".to_string(),
            "m_hActiveWeapon".to_string(),
            "m_steamID".to_string(),
            "m_hMyWeapons".to_string(),
        ];

        let settings = ParserInputs {
            real_name_to_og_name: AHashMap::default(),
            wanted_players: vec![], // Parse all players
            wanted_player_props: wanted_props.clone(),
            wanted_other_props: wanted_props,
            wanted_events: vec![],
            wanted_prop_states: AHashMap::default(),
            parse_ents: true,
            wanted_ticks: (self.config.start_tick..=self.config.end_tick).collect(),
            parse_projectiles: false,
            parse_grenades: false,
            only_header: false,
            list_props: false,
            only_convars: false,
            huffman_lookup_table: &huf,
            order_by_steamid: false,
            fallback_bytes: None,
        };

        let mut parser = Parser::new(settings, parser::parse_demo::ParsingMode::Normal);
        let output = parser.parse_demo(&mmap)
            .map_err(|e| anyhow!("Failed to parse demo: {}", e))?;

        let mut unique_skins = HashSet::new();
        let name_to_id = &output.prop_controller.name_to_id;

        let item_def_id = name_to_id.get("m_iItemDefinitionIndex").cloned();
        let paint_kit_id = name_to_id.get("m_nFallbackPaintKit").cloned();
        let steam_id_id = name_to_id.get("m_steamID").cloned();
        let active_weapon_id = name_to_id.get("m_hActiveWeapon").cloned();
        let my_weapons_id = name_to_id.get("m_hMyWeapons").cloned();
        let stickers_id = name_to_id.get("m_AttributeManager.m_Item.m_AttributeList.0.m_iRawValue.0").cloned();

        if let (Some(item_def_id), Some(paint_kit_id), Some(steam_id_id), Some(active_weapon_id), Some(my_weapons_id)) = (item_def_id, paint_kit_id, steam_id_id, active_weapon_id, my_weapons_id) {
            if let (Some(item_def_col), Some(paint_kit_col), Some(steam_id_col), Some(active_weapon_col), Some(my_weapons_col)) =
                (output.df.get(&item_def_id), output.df.get(&paint_kit_id), output.df.get(&steam_id_id), output.df.get(&active_weapon_id), output.df.get(&my_weapons_id))
            {
                if let (Some(VarVec::U32(item_def_vec)), Some(VarVec::U32(paint_kit_vec)), Some(VarVec::U64(steam_id_vec)), Some(VarVec::U64(active_weapon_vec)), Some(VarVec::U64Vec(my_weapons_vec))) =
                    (&item_def_col.data, &paint_kit_col.data, &steam_id_col.data, &active_weapon_col.data, &my_weapons_col.data)
                {
                    let mut weapon_map = AHashMap::new();
                    for (i, handle) in my_weapons_vec.iter().enumerate() {
                        for wep_handle in handle {
                            if let Some(wep_handle) = wep_handle {
                                weapon_map.insert(*wep_handle, i);
                            }
                        }
                    }

                    for i in 0..steam_id_vec.len() {
                        if let Some(steam_id) = steam_id_vec[i] {
                            if steam_id == self.config.steamid {
                                if let Some(active_weapon_handle) = active_weapon_vec[i] {
                                    if let Some(weapon_idx) = weapon_map.get(&active_weapon_handle) {
                                        if let (Some(def_index), Some(paint_index)) = (item_def_vec[*weapon_idx], paint_kit_vec[*weapon_idx]) {
                                            let weapon_name = WEAPON_DEFS.get(&def_index).map_or_else(
                                                || format!("Weapon_{}", def_index),
                                                |s| s.to_string(),
                                            );
                                            let paint_name = PAINT_KITS.get(&paint_index).map_or_else(
                                                || format!("Paint_{}", paint_index),
                                                |s| s.to_string(),
                                            );

                                            let stickers = if let Some(stickers_id) = stickers_id {
                                                if let Some(stickers_col) = output.df.get(&stickers_id) {
                                                    if let Some(VarVec::Stickers(stickers_vec)) = &stickers_col.data {
                                                        if let Some(weapon_stickers) = stickers_vec.get(*weapon_idx) {
                                                            weapon_stickers
                                                                .iter()
                                                                .map(|s| {
                                                                    if s.name.is_empty() {
                                                                        format!("Sticker_{}", s.id)
                                                                    } else {
                                                                        s.name.clone()
                                                                    }
                                                                })
                                                                .collect()
                                                        } else {
                                                            Vec::new()
                                                        }
                                                    } else {
                                                        Vec::new()
                                                    }
                                                } else {
                                                    Vec::new()
                                                }
                                            } else {
                                                Vec::new()
                                            };
                                            unique_skins.insert(WeaponSkinData::new(weapon_name, paint_name, stickers));
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        Ok(unique_skins)
    }
}

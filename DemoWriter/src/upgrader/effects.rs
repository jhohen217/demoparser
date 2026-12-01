//! CS2 weapon particle effects, magazine drops, hit bone remapping, and attachment hashes.

use crate::upgrader::wire::source2_resource_id;
use ahash::AHashMap;
use csgoproto::c_user_msg_particle_manager::{CreateParticle, UpdateParticleEnt};
use csgoproto::{CUserMsgParticleManager, CcsUsrMsgWeaponMagDrop, ParticleMessage};
use prost::Message as _;
use serde::Serialize;
use std::collections::BTreeSet;

/// `CUtlStringToken` hash for third-person weapon hierarchy attachment (`m_hierarchyAttachName`).
pub const WEAPON_ATTACH_HASH: u32 = 973_653_956;
/// `CUtlStringToken("clip")` hash used in `CCSUsrMsg_WeaponMagDrop.secondary_data`.
pub const MAG_DROP_CLIP_HASH: i32 = -736_081_269;
/// Net-message type for `UM_ParticleManager`.
pub const UM_PARTICLE_MANAGER: u32 = 145;
/// Net-message type for `CS_UM_WeaponMagDrop`.
pub const CS_UM_WEAPON_MAG_DROP: u32 = 389;

const DEFAULT_MAG_DROP_DELAY_TICKS: i32 = 18;

/// Remap pre-AG2 `worldmodel` / `character_fxmodel_poser` bone indices to the 86-bone AG2 skeleton.
#[inline]
pub fn remap_legacy_hit_bone(bone: i32) -> i32 {
    match bone {
        0..=10 => bone + 1,
        12..=15 => bone,
        22..=27 => bone - 5,
        _ => bone,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct WeaponEffectSpec {
    pub muzzle_vpcf: &'static str,
    pub muzzle_cfg: Option<&'static str>,
    pub shell_vpcf: Option<&'static str>,
    pub drops_mag: bool,
    pub mag_drop_delay_ticks: i32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum WeaponEffectKind {
    Fire,
    ReloadMagDrop,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct WeaponEffectEvent {
    pub tick: i32,
    pub weapon_entity: i32,
    pub weapon_serial: u32,
    pub weapon_name: &'static str,
    pub silenced: bool,
    pub kind: WeaponEffectKind,
}

pub fn weapon_effect_spec(weapon_name: &str, silenced: bool) -> Option<WeaponEffectSpec> {
    let (muzzle_vpcf, muzzle_cfg, shell_vpcf, drops_mag) = match weapon_name {
        "weapon_ak47" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_ak47.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf"),
            true,
        ),
        "weapon_aug" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_aug.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf"),
            true,
        ),
        "weapon_deagle" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_deagle.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_deagle.vpcf"),
            true,
        ),
        "weapon_m4a1_silencer" => {
            let (m, cfg) = if silenced {
                (
                    "particles/unified_weapon_fx/uweapon_muzsilenced_rif.vpcf",
                    Some("thirdperson"),
                )
            } else {
                (
                    "particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf",
                    Some("game"),
                )
            };
            (
                m,
                cfg,
                Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf"),
                true,
            )
        }
        "weapon_m4a1" | "weapon_famas" | "weapon_galilar" | "weapon_sg556" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf"),
            true,
        ),
        "weapon_m249" | "weapon_negev" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_mach.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf"),
            true,
        ),
        "weapon_awp" => (
            "particles/unified_weapon_fx/weapon_muzzleflash_snip.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_awp.vpcf"),
            true,
        ),
        "weapon_ssg08" => (
            "particles/unified_weapon_fx/weapon_muzzleflash_ssg08.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_awp.vpcf"),
            true,
        ),
        "weapon_g3sg1" | "weapon_scar20" => (
            "particles/unified_weapon_fx/weapon_muzzleflash_snip_ar.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_rifle.vpcf"),
            true,
        ),
        "weapon_nova" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_shot.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_shotgun_nova.vpcf"),
            false,
        ),
        "weapon_mag7" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_shot.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_shotgun_mag7.vpcf"),
            true,
        ),
        "weapon_xm1014" | "weapon_sawedoff" => (
            "particles/unified_weapon_fx/uweapon_muzflsh_shot.vpcf",
            Some("game"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_shotgun.vpcf"),
            false,
        ),
        "weapon_usp_silencer" => {
            let (m, cfg) = if silenced {
                (
                    "particles/unified_weapon_fx/uweapon_muzsilenced_subm.vpcf",
                    None,
                )
            } else {
                (
                    "particles/unified_weapon_fx/uweapon_muzzleflash_pist.vpcf",
                    Some("thirdperson"),
                )
            };
            (
                m,
                cfg,
                Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_9mm.vpcf"),
                true,
            )
        }
        "weapon_mp5sd" => (
            "particles/unified_weapon_fx/uweapon_muzsilenced_subm.vpcf",
            None,
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_9mm.vpcf"),
            true,
        ),
        "weapon_mac10" | "weapon_ump45" => (
            "particles/unified_weapon_fx/uweapon_muzzleflash_subm.vpcf",
            Some("thirdperson"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_45acp.vpcf"),
            true,
        ),
        "weapon_p90" => (
            "particles/unified_weapon_fx/uweapon_muzzleflash_subm.vpcf",
            Some("thirdperson"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_57.vpcf"),
            true,
        ),
        "weapon_mp7" | "weapon_mp9" | "weapon_bizon" => (
            "particles/unified_weapon_fx/uweapon_muzzleflash_subm.vpcf",
            Some("thirdperson"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_9mm.vpcf"),
            true,
        ),
        "weapon_fiveseven" => (
            "particles/unified_weapon_fx/uweapon_muzzleflash_pist.vpcf",
            Some("thirdperson"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_57.vpcf"),
            true,
        ),
        "weapon_glock" | "weapon_hkp2000" | "weapon_p250" | "weapon_cz75a"
        | "weapon_tec9" | "weapon_elite" => (
            "particles/unified_weapon_fx/uweapon_muzzleflash_pist.vpcf",
            Some("thirdperson"),
            Some("particles/weapons/cs_weapon_fx/weapon_shell_casing_9mm.vpcf"),
            true,
        ),
        "weapon_revolver" => (
            "particles/unified_weapon_fx/uweapon_muzzleflash_pist_revolver.vpcf",
            Some("thirdperson"),
            None,
            false,
        ),
        _ => return None,
    };
    Some(WeaponEffectSpec {
        muzzle_vpcf,
        muzzle_cfg,
        shell_vpcf,
        drops_mag,
        mag_drop_delay_ticks: if drops_mag {
            DEFAULT_MAG_DROP_DELAY_TICKS
        } else {
            0
        },
    })
}

pub fn build_weapon_mag_drop_msg(weapon_entity: i32) -> (u32, Vec<u8>) {
    let msg = CcsUsrMsgWeaponMagDrop {
        entidx: Some(weapon_entity),
        secondary_data: Some(MAG_DROP_CLIP_HASH),
        server_event: Some(true),
    };
    (CS_UM_WEAPON_MAG_DROP, msg.encode_to_vec())
}

pub fn build_particle_create_msgs(
    particle_index: u32,
    vpcf_path: &str,
    weapon_ehandle: u32,
    cp_config: Option<&str>,
) -> Vec<(u32, Vec<u8>)> {
    let hash = source2_resource_id(vpcf_path);
    match cp_config {
        Some(cfg) => {
            let create = CUserMsgParticleManager {
                r#type: Some(ParticleMessage::GameParticleManagerEventCreate as i32),
                index: Some(particle_index),
                create_particle: Some(CreateParticle {
                    particle_name_index: Some(hash),
                    attach_type: Some(-1),
                    entity_handle: Some(weapon_ehandle),
                    control_point_configuration: Some(cfg.to_owned()),
                    cluster: Some(false),
                    ..Default::default()
                }),
                ..Default::default()
            };
            vec![(UM_PARTICLE_MANAGER, create.encode_to_vec())]
        }
        None => {
            let create = CUserMsgParticleManager {
                r#type: Some(ParticleMessage::GameParticleManagerEventCreate as i32),
                index: Some(particle_index),
                create_particle: Some(CreateParticle {
                    particle_name_index: Some(hash),
                    attach_type: Some(0),
                    entity_handle: Some(weapon_ehandle),
                    cluster: Some(false),
                    ..Default::default()
                }),
                ..Default::default()
            };
            let update_ent = CUserMsgParticleManager {
                r#type: Some(ParticleMessage::GameParticleManagerEventUpdateEnt as i32),
                index: Some(particle_index),
                update_particle_ent: Some(UpdateParticleEnt {
                    control_point: Some(0),
                    entity_handle: Some(weapon_ehandle),
                    attach_type: Some(4),
                    attachment: Some(2),
                    include_wearables: Some(true),
                    ..Default::default()
                }),
                ..Default::default()
            };
            vec![
                (UM_PARTICLE_MANAGER, create.encode_to_vec()),
                (UM_PARTICLE_MANAGER, update_ent.encode_to_vec()),
            ]
        }
    }
}

pub fn build_effect_messages(
    events: &[WeaponEffectEvent],
    start_particle_index: u32,
    ordinary_ticks: &BTreeSet<i32>,
) -> (AHashMap<i32, Vec<(u32, Vec<u8>)>>, BTreeSet<String>) {
    let mut by_tick = AHashMap::<i32, Vec<(u32, Vec<u8>)>>::new();
    let mut required_paths = BTreeSet::<String>::new();
    let mut next_pidx = start_particle_index.max(1);

    for ev in events {
        let Some(spec) = weapon_effect_spec(ev.weapon_name, ev.silenced) else {
            continue;
        };
        let weapon_ehandle = (ev.weapon_serial << 14) | ((ev.weapon_entity as u32) & 0x3FFF);
        match ev.kind {
            WeaponEffectKind::Fire => {
                if !ordinary_ticks.contains(&ev.tick) {
                    continue;
                }
                let pidx_muz = next_pidx;
                next_pidx = next_pidx.saturating_add(1);
                required_paths.insert(spec.muzzle_vpcf.to_owned());
                by_tick
                    .entry(ev.tick)
                    .or_default()
                    .extend(build_particle_create_msgs(
                        pidx_muz,
                        spec.muzzle_vpcf,
                        weapon_ehandle,
                        spec.muzzle_cfg,
                    ));
                if let Some(shell) = spec.shell_vpcf {
                    let pidx_shell = next_pidx;
                    next_pidx = next_pidx.saturating_add(1);
                    required_paths.insert(shell.to_owned());
                    by_tick
                        .entry(ev.tick)
                        .or_default()
                        .extend(build_particle_create_msgs(
                            pidx_shell,
                            shell,
                            weapon_ehandle,
                            Some("shell_eject"),
                        ));
                }
            }
            WeaponEffectKind::ReloadMagDrop => {
                if !spec.drops_mag {
                    continue;
                }
                let target_tick = ev.tick.saturating_add(spec.mag_drop_delay_ticks);
                let Some(&emit_tick) = ordinary_ticks
                    .range(target_tick..=target_tick.saturating_add(2))
                    .next()
                else {
                    continue;
                };
                by_tick
                    .entry(emit_tick)
                    .or_default()
                    .push(build_weapon_mag_drop_msg(ev.weapon_entity));
            }
        }
    }

    (by_tick, required_paths)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;

    #[test]
    fn legacy_hit_bone_remap_matches_ag2_skeleton() {
        assert_eq!(remap_legacy_hit_bone(0), 1);
        assert_eq!(remap_legacy_hit_bone(6), 7);
        assert_eq!(remap_legacy_hit_bone(10), 11);
        assert_eq!(remap_legacy_hit_bone(12), 12);
        assert_eq!(remap_legacy_hit_bone(15), 15);
        assert_eq!(remap_legacy_hit_bone(22), 17);
        assert_eq!(remap_legacy_hit_bone(27), 22);
        assert_eq!(remap_legacy_hit_bone(30), 30);
    }

    #[test]
    fn weapon_mag_drop_protobuf_roundtrip() {
        let (msg_type, payload) = build_weapon_mag_drop_msg(393);
        assert_eq!(msg_type, CS_UM_WEAPON_MAG_DROP);
        let decoded = CcsUsrMsgWeaponMagDrop::decode(payload.as_slice()).unwrap();
        assert_eq!(decoded.entidx, Some(393));
        assert_eq!(decoded.secondary_data, Some(MAG_DROP_CLIP_HASH));
        assert_eq!(decoded.server_event, Some(true));
    }

    #[test]
    fn particle_create_msgs_roundtrip_standard_and_silenced() {
        let std_msgs = build_particle_create_msgs(
            366,
            "particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf",
            12_124_472,
            Some("game"),
        );
        assert_eq!(std_msgs.len(), 1);
        assert_eq!(std_msgs[0].0, UM_PARTICLE_MANAGER);
        let p0 = CUserMsgParticleManager::decode(std_msgs[0].1.as_slice()).unwrap();
        assert_eq!(p0.r#type, Some(0));
        assert_eq!(p0.index, Some(366));
        let cp0 = p0.create_particle.unwrap();
        assert_eq!(
            cp0.particle_name_index,
            Some(source2_resource_id(
                "particles/unified_weapon_fx/uweapon_muzflsh_riffle.vpcf"
            ))
        );
        assert_eq!(cp0.attach_type, Some(-1));
        assert_eq!(cp0.entity_handle, Some(12_124_472));
        assert_eq!(cp0.control_point_configuration.as_deref(), Some("game"));

        let sil_msgs = build_particle_create_msgs(
            367,
            "particles/unified_weapon_fx/uweapon_muzsilenced_subm.vpcf",
            5_521_535,
            None,
        );
        assert_eq!(sil_msgs.len(), 2);
        let s0 = CUserMsgParticleManager::decode(sil_msgs[0].1.as_slice()).unwrap();
        assert_eq!(s0.r#type, Some(0));
        let scp = s0.create_particle.unwrap();
        assert_eq!(scp.attach_type, Some(0));
        assert_eq!(scp.control_point_configuration, None);
        let s1 = CUserMsgParticleManager::decode(sil_msgs[1].1.as_slice()).unwrap();
        assert_eq!(s1.r#type, Some(5));
        assert_eq!(s1.index, Some(367));
        let ue = s1.update_particle_ent.unwrap();
        assert_eq!(ue.entity_handle, Some(5_521_535));
        assert_eq!(ue.attach_type, Some(4));
        assert_eq!(ue.attachment, Some(2));
        assert_eq!(ue.include_wearables, Some(true));
    }

    #[test]
    fn all_weapon_effect_vpcf_paths_exist_in_vpk_index() {
        let index_path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("tools/upgrader/profiles/vpk_asset_index_14200.json");
        if !index_path.is_file() {
            return;
        }
        #[derive(serde::Deserialize)]
        struct VpkIndexDoc {
            paths: Vec<String>,
        }
        let doc: VpkIndexDoc =
            serde_json::from_slice(&std::fs::read(&index_path).unwrap()).unwrap();
        let set: BTreeSet<String> = doc.paths.into_iter().collect();

        let weapons = [
            "weapon_ak47",
            "weapon_aug",
            "weapon_deagle",
            "weapon_m4a1_silencer",
            "weapon_m4a1",
            "weapon_famas",
            "weapon_galilar",
            "weapon_sg556",
            "weapon_m249",
            "weapon_negev",
            "weapon_awp",
            "weapon_ssg08",
            "weapon_g3sg1",
            "weapon_scar20",
            "weapon_nova",
            "weapon_mag7",
            "weapon_xm1014",
            "weapon_sawedoff",
            "weapon_usp_silencer",
            "weapon_mp5sd",
            "weapon_mac10",
            "weapon_ump45",
            "weapon_p90",
            "weapon_mp7",
            "weapon_mp9",
            "weapon_bizon",
            "weapon_fiveseven",
            "weapon_glock",
            "weapon_hkp2000",
            "weapon_p250",
            "weapon_cz75a",
            "weapon_tec9",
            "weapon_elite",
            "weapon_revolver",
        ];
        for w in weapons {
            for sil in [false, true] {
                let spec = weapon_effect_spec(w, sil).unwrap();
                let m = format!("{}_c", spec.muzzle_vpcf);
                assert!(set.contains(&m), "missing VPK muzzle vpcf for {w}: {m}");
                if let Some(sh) = spec.shell_vpcf {
                    let s = format!("{sh}_c");
                    assert!(set.contains(&s), "missing VPK shell vpcf for {w}: {s}");
                }
            }
        }
    }
}

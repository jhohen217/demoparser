//! Weapon name mapping utilities for ParseGrenades
//! 
//! Provides functions to clean and normalize weapon names to match
//! the canonical naming schema from weapon_mapper.rs

/// Clean weapon name by removing common prefixes
/// 
/// Strips "weapon_" prefix to get clean weapon names (e.g., "weapon_ak47" -> "ak47")
pub fn clean_weapon_name(weapon: &str) -> String {
    weapon.strip_prefix("weapon_").unwrap_or(weapon).to_string()
}

/// Clean projectile type name to canonical grenade name
/// 
/// Maps CS2 projectile class names to canonical weapon names from weapon_mapper.rs:
/// - CHEGrenadeProjectile -> hegrenade
/// - CFlashbangProjectile -> flashbang
/// - CSmokeGrenadeProjectile -> smokegrenade
/// - CMolotovProjectile -> molotov
/// - CIncendiaryGrenade -> incgrenade
/// - CDecoyProjectile -> decoy
pub fn clean_projectile_name(projectile_type: &str) -> String {
    match projectile_type {
        "CHEGrenadeProjectile" => "hegrenade".to_string(),
        "CFlashbangProjectile" => "flashbang".to_string(),
        "CSmokeGrenadeProjectile" => "smokegrenade".to_string(),
        "CMolotovProjectile" => "molotov".to_string(),
        "CIncendiaryGrenade" => "incgrenade".to_string(),
        "CDecoyProjectile" => "decoy".to_string(),
        _ => projectile_type.to_string(), // Fallback to original if unknown
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_clean_weapon_name() {
        assert_eq!(clean_weapon_name("weapon_ak47"), "ak47");
        assert_eq!(clean_weapon_name("weapon_mp9"), "mp9");
        assert_eq!(clean_weapon_name("ak47"), "ak47"); // No prefix
    }

    #[test]
    fn test_clean_projectile_name() {
        assert_eq!(clean_projectile_name("CHEGrenadeProjectile"), "hegrenade");
        assert_eq!(clean_projectile_name("CFlashbangProjectile"), "flashbang");
        assert_eq!(clean_projectile_name("CSmokeGrenadeProjectile"), "smokegrenade");
        assert_eq!(clean_projectile_name("CMolotovProjectile"), "molotov");
        assert_eq!(clean_projectile_name("CIncendiaryGrenade"), "incgrenade");
        assert_eq!(clean_projectile_name("CDecoyProjectile"), "decoy");
    }
}

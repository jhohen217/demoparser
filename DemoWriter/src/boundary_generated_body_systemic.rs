//! Six contiguous donor windows with a single actual-qualified recipient exit.
//! Existing generated-body V2 modules and private encoded values are unchanged.
use super::*;
use serde_json::Value;
use sha2::{Digest, Sha256};

#[derive(Clone, Debug, serde::Deserialize)]
pub struct SystemicBodyGroup {
    pub window: String,
    pub donor: String,
    pub donor_sha256: String,
    pub mappings: Vec<BorrowedBodyMapping>,
}
#[derive(Clone, Debug, serde::Deserialize)]
pub struct SystemicBodyMapping {
    pub schema: String,
    pub target_sha256: String,
    pub first_tick: i32,
    pub last_tick: i32,
    pub restore_tick: i32,
    pub groups: Vec<SystemicBodyGroup>,
    pub expected_pawn_ticks: usize,
    pub expected_field_writes: usize,
}
const PAWNS: [i32; 10] = [95, 143, 152, 177, 211, 213, 298, 302, 326, 381];
pub struct SystemicNativeZeroRestore {
    candidate: String,
    generations: BTreeMap<i32, (u32, u32)>,
    restore_tick: i32,
}
fn sha(bytes: &[u8]) -> String {
    format!("{:X}", Sha256::digest(bytes))
}

pub fn validate_systemic_body_mapping(
    mapping: &SystemicBodyMapping,
) -> Result<BTreeMap<i32, (u32, u32)>> {
    ensure!(
        mapping.schema == "systemic-generated-body-mapping.14188.v1"
            && mapping.first_tick == 1549
            && mapping.last_tick == 2547
            && mapping.restore_tick == 2548
            && mapping.groups.len() == 6,
        "systemic body scope must cover the exact six contiguous windows"
    );
    let mut generations = BTreeMap::new();
    let mut last = BTreeMap::new();
    let mut count = 0usize;
    for (group, window) in mapping
        .groups
        .iter()
        .zip(["wB", "wC", "wD", "wE", "wF1", "wF2"])
    {
        ensure!(
            group.window == window && group.mappings.len() == 10,
            "systemic window order/pawn count differs"
        );
        let mut seen = BTreeSet::new();
        let bounds = group
            .mappings
            .first()
            .and_then(|m| m.ticks.first().zip(m.ticks.last()))
            .map(|(a, b)| (a.target_tick, b.target_tick))
            .context("systemic group interval empty")?;
        for m in &group.mappings {
            ensure!(
                PAWNS.contains(&m.target_entity)
                    && seen.insert(m.target_entity)
                    && m.target_class == 41
                    && m.target_serial < 0x20000
                    && m.donor_paths.len() == 4
                    && m.target_paths
                        == vec![vec![12, 7], vec![12, 48], vec![12, 49], vec![12, 50]]
                    && m.donor_paths == vec![vec![9, 7], vec![9, 16], vec![9, 17], vec![9, 18]],
                "systemic body exact class/path scope differs"
            );
            let first = m.ticks.first().context("systemic body interval empty")?;
            ensure!(
                (first.target_tick, m.ticks.last().unwrap().target_tick) == bounds,
                "systemic ten-actor window bounds differ"
            );
            let expected = last
                .get(&m.target_entity)
                .map(|t: &i32| t.checked_add(1))
                .unwrap_or(Some(mapping.first_tick));
            ensure!(
                Some(first.target_tick) == expected,
                "systemic body windows overlap or have a gap"
            );
            ensure!(
                m.ticks.windows(2).all(|p| p[0].target_tick.checked_add(1)
                    == Some(p[1].target_tick)
                    && p[0].donor_tick.checked_add(1) == Some(p[1].donor_tick)),
                "systemic mapped ticks are not contiguous"
            );
            if let Some(old) =
                generations.insert(m.target_entity, (m.target_class, m.target_serial))
            {
                ensure!(
                    old == (m.target_class, m.target_serial),
                    "systemic recipient generation changes at a handoff"
                );
            }
            last.insert(m.target_entity, m.ticks.last().unwrap().target_tick);
            count += m.ticks.len();
        }
    }
    ensure!(
        last.len() == 10
            && last.values().all(|t| *t == mapping.last_tick)
            && count == 9990
            && mapping.expected_pawn_ticks == count
            && mapping.expected_field_writes == count * 4 + 40,
        "systemic complete9990 pawn-tick/40000-field scope differs"
    );
    Ok(generations)
}

/// Qualification is independently replayed by the pinned Python engine-pause
/// validator in the CLI. The token additionally binds each admitted raw row to
/// this actual recipient class/generation and the exact closed archived result.
pub fn qualify_systemic_native_body_zero_restore(
    mapping: &SystemicBodyMapping,
    receipt: &Value,
    qualification: &Value,
    candidate_sha256: &str,
) -> Result<SystemicNativeZeroRestore> {
    let generations = validate_systemic_body_mapping(mapping)?;
    ensure!(
        mapping.target_sha256 == candidate_sha256
            && qualification["candidate_sha256"] == candidate_sha256
            && qualification["schema"]
                == "generated-body-native-positive-zero-qualification.14188.v2"
            && qualification["loaded_candidate_and_closed_session_joined"] == true
            && qualification["native_zero_qualified"] == true
            && qualification["acceptance"] == false
            && qualification["physical_acceptance"] == false
            && qualification["native_angles_used_as_wire_restore"] == false,
        "systemic native qualification candidate/scope differs"
    );
    ensure!(
        receipt["normal_owned_cleanup"] == true && receipt["acceptance"] == false,
        "systemic native result not normally closed"
    );
    let cases = receipt["cases"]
        .as_array()
        .context("systemic native cases absent")?;
    let qualified = qualification["rows"]
        .as_array()
        .context("systemic admitted raw rows absent")?;
    ensure!(
        cases.len() == 2 && qualified.len() == 20,
        "systemic qualification needs20 samples in2 sessions"
    );
    let mut seen = BTreeSet::new();
    for (case, tick) in cases
        .iter()
        .zip([mapping.first_tick - 1, mapping.restore_tick])
    {
        ensure!(
            case["case"]["public_tick"].as_i64() == Some(tick as i64)
                && case["case"]["candidate_sha256"] == candidate_sha256
                && case["cleanup"]["normal_finish"] == true
                && case["cleanup"]["config_restored"] == true
                && case["owned_exit_code"].as_i64() == Some(0),
            "systemic boundary case/normal cleanup differs"
        );
        let raw = &case["words"]["raw"];
        ensure!(
            raw["before"] == raw["after"]
                && raw["before"] == raw["engine_pause_two_pass"]["before"]
                && raw["after"] == raw["engine_pause_two_pass"]["after"],
            "systemic raw two-pass body rows differ"
        );
        let rows = raw["before"]
            .as_array()
            .context("systemic raw body rows absent")?;
        ensure!(rows.len() == 10, "systemic raw body count differs");
        for row in rows {
            let entity = i32::try_from(
                row["entity"]
                    .as_i64()
                    .context("systemic entity must be integer")?,
            )?;
            let (class, serial) = *generations
                .get(&entity)
                .context("systemic raw actor not mapped")?;
            let handle = (serial as u64) << 15 | entity as u64;
            ensure!(
                row["class_id"].as_u64() == Some(class as u64)
                    && row["serial"].as_u64() == Some(serial as u64)
                    && row["full_handle"].as_u64() == Some(handle)
                    && row["identity"]["handle"].as_u64() == Some(handle)
                    && row["model_state_root_offsets_raw_hex"] == "000000000000000000000000"
                    && seen.insert((entity, tick)),
                "systemic raw generation/positivezero scope differs"
            );
            let matched = qualified
                .iter()
                .filter(|r| {
                    r["entity"].as_i64() == Some(entity as i64)
                        && r["public_tick"].as_i64() == Some(tick as i64)
                })
                .collect::<Vec<_>>();
            ensure!(
                matched.len() == 1
                    && matched[0]["serial"].as_u64() == Some(serial as u64)
                    && matched[0]["full_handle"].as_u64() == Some(handle)
                    && matched[0]["model"] == row["model"]
                    && matched[0]["XYZ_raw_hex"] == row["model_state_root_offsets_raw_hex"]
                    && matched[0]["native_angles_raw_hex"] == row["m_angRotation_raw_hex"],
                "systemic admitted row differs from actual raw boundary row"
            );
        }
    }
    ensure!(
        seen.len() == 20,
        "systemic native sample coverage incomplete"
    );
    Ok(SystemicNativeZeroRestore {
        candidate: candidate_sha256.to_owned(),
        generations,
        restore_tick: mapping.restore_tick,
    })
}

pub fn borrow_systemic_generated_body_state(
    target: &[u8],
    donors: &[Vec<u8>],
    mapping: &SystemicBodyMapping,
    proof: &SystemicNativeZeroRestore,
) -> Result<Vec<ScheduledFieldWrite>> {
    let generations = validate_systemic_body_mapping(mapping)?;
    ensure!(
        sha(target) == mapping.target_sha256
            && proof.candidate == mapping.target_sha256
            && generations == proof.generations
            && mapping.restore_tick == proof.restore_tick
            && donors.len() == mapping.groups.len(),
        "systemic donor/recipient/proof scope differs"
    );
    let mut writes = Vec::new();
    for (group, donor) in mapping.groups.iter().zip(donors) {
        ensure!(
            sha(donor) == group.donor_sha256,
            "systemic donor bytes changed"
        );
        writes.extend(borrow_generated_body_state(target, donor, &group.mappings)?);
    }
    let first = &mapping.groups[0];
    let mut angles = Vec::new();
    let mut offsets = Vec::new();
    for m in &first.mappings {
        angles.push(BorrowedBodyMapping {
            donor_entity: m.target_entity,
            donor_class: m.target_class,
            donor_serial: m.target_serial,
            target_entity: m.target_entity,
            target_class: m.target_class,
            target_serial: m.target_serial,
            donor_paths: vec![m.target_paths[0].clone()],
            target_paths: vec![m.target_paths[0].clone()],
            ticks: vec![BorrowedBodyTick {
                donor_tick: mapping.restore_tick,
                target_tick: mapping.restore_tick,
            }],
        });
        offsets.push(BorrowedBodyMapping {
            donor_entity: m.donor_entity,
            donor_class: m.donor_class,
            donor_serial: m.donor_serial,
            target_entity: m.target_entity,
            target_class: m.target_class,
            target_serial: m.target_serial,
            donor_paths: m.donor_paths[1..].to_vec(),
            target_paths: m.target_paths[1..].to_vec(),
            ticks: vec![BorrowedBodyTick {
                donor_tick: m.ticks[0].donor_tick,
                target_tick: mapping.restore_tick,
            }],
        });
    }
    // Read each frozen source stream once for the final restore batch. Both
    // factories retain their individual descriptor, lifetime and exact Bits
    // checks; no default value or native-angle wire encoding is introduced.
    writes.extend(borrow_generated_body_state(target, target, &angles)?);
    writes.extend(generated_body::borrow_baseline_root_zeros(
        target, &donors[0], &offsets,
    )?);
    ensure!(
        writes.len() == 40000,
        "systemic exact39960+40 schedule size differs"
    );
    Ok(writes)
}

#[cfg(all(test, feature = "fixture-tests"))]
mod tests {
    use super::*;
    fn actual() -> SystemicBodyMapping {
        let path=std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/six-donor-mapping-v1.json");
        serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap()
    }
    #[test]
    fn actual_sixty_mappings_contiguous_9990() {
        let mapping = actual();
        let rows = validate_systemic_body_mapping(&mapping).unwrap();
        assert_eq!(rows.len(), 10);
        assert_eq!(rows[&326], (41, 689));
    }
    #[test]
    fn same_entity_serial_drift_and_internal_gap_refused() {
        let mut m = actual();
        m.groups[1].mappings[0].target_serial += 1;
        assert!(validate_systemic_body_mapping(&m).is_err());
        let mut m = actual();
        m.groups[1].mappings[0].ticks[0].target_tick += 1;
        assert!(validate_systemic_body_mapping(&m).is_err());
    }
    #[test]
    fn donor_gap_duplicate_or_wrong_paths_refused() {
        let mut m = actual();
        m.groups[0].mappings[0].ticks[1].donor_tick += 1;
        assert!(validate_systemic_body_mapping(&m).is_err());
        let mut m = actual();
        m.groups[1].mappings[0].target_entity = m.groups[1].mappings[1].target_entity;
        assert!(validate_systemic_body_mapping(&m).is_err());
        let mut m = actual();
        m.groups[0].mappings[0].donor_paths[0][1] += 1;
        assert!(validate_systemic_body_mapping(&m).is_err());
    }
}

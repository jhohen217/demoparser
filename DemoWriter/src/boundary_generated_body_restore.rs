//! Native-qualified reset for an absent recipient root-offset value.
use super::generated_body::borrow_baseline_root_zeros;
use super::*;
use serde_json::Value;

/// Only minted from the complete closed native result and its pinned plan.
pub struct NativeBodyZeroRestore {
    candidate_sha256: String,
    scopes: BTreeSet<(i32, i32)>,
}

fn integer(value: &Value, label: &str) -> Result<i64> {
    value
        .as_i64()
        .with_context(|| format!("native restore {label} must be an integer"))
}
fn finite_words(value: &Value, count: usize, label: &str) -> Result<Vec<f32>> {
    let text = value
        .as_str()
        .with_context(|| format!("native restore {label} raw bytes absent"))?;
    ensure!(
        text.len() == count * 8 && text.is_ascii(),
        "native restore {label} raw width differs"
    );
    let bytes = (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16))
        .collect::<std::result::Result<Vec<_>, _>>()?;
    let words = bytes
        .chunks_exact(4)
        .map(|b| f32::from_le_bytes(b.try_into().unwrap()))
        .collect::<Vec<_>>();
    ensure!(
        words.iter().all(|v| v.is_finite()),
        "native restore {label} nonfinite"
    );
    Ok(words)
}

/// This admits operand identity/default evidence, never native pose acceptance.
pub fn qualify_native_body_zero_restore(
    receipt: &Value,
    plan: &Value,
    candidate_sha256: &str,
    mappings: &[BorrowedBodyMapping],
    restore_tick: i32,
) -> Result<NativeBodyZeroRestore> {
    ensure!(
        receipt["schema"] == "owned-controller-words-diagnostic-run.14188.v3"
            && receipt["normal_owned_cleanup"] == true
            && receipt["acceptance"] == false
            && integer(&receipt["images"], "images")? == 0
            && integer(&receipt["native_calls"], "native calls")? == 0
            && integer(&receipt["process_memory_writes"], "memory writes")? == 0,
        "native restore result is not closed read-only evidence"
    );
    ensure!(
        plan["schema"] == "owned-awp-owner-body-restore-diagnostic-plan.14188.v1"
            && receipt["inputs"] == plan["inputs"],
        "native restore plan/input binding differs"
    );
    let fence = &receipt["host_after"];
    ensure!(
        fence["occupancy_and_known_baselines_clear"] == true
            && fence["schema"] == "conversion-lane-read-only-census.14188.v2"
            && integer(
                &fence["latest_all_nvidia_provider_event"]["record_id"],
                "Nvidia fence event"
            )? == 76277
            && fence["apps"].as_array().is_some_and(Vec::is_empty)
            && fence["ports"].as_array().is_some_and(Vec::is_empty),
        "native restore final host fence is not clear"
    );
    let mut scopes = BTreeSet::new();
    for map in mappings {
        let first = map
            .ticks
            .first()
            .context("native restore mapping empty")?
            .target_tick
            .checked_sub(1)
            .context("native restore lower boundary overflow")?;
        for tick in [first, restore_tick] {
            scopes.insert((map.target_entity, tick));
        }
    }
    let rows = receipt["cases"]
        .as_array()
        .context("native restore cases absent")?;
    let planned = plan["cases"]
        .as_array()
        .context("native restore planned cases absent")?;
    ensure!(
        rows.len() == scopes.len() && planned.len() == rows.len(),
        "native restore case count differs"
    );
    let mut seen = BTreeSet::new();
    for (row, case) in rows.iter().zip(planned) {
        ensure!(
            &row["case"] == case && case["candidate_sha256"] == candidate_sha256,
            "native restore exact case/candidate differs"
        );
        ensure!(
            case["expected_model"] == "agents/models/ctm_sas/ctm_sas.vmdl",
            "native restore model is not exact current SAS"
        );
        let tick = i32::try_from(integer(&case["public_tick"], "public tick")?)?;
        let entity = i32::try_from(integer(&case["source_pawn_index"], "pawn index")?)?;
        ensure!(
            scopes.contains(&(entity, tick)) && seen.insert((entity, tick)),
            "native restore boundary scope differs"
        );
        ensure!(
            row["diagnostic_error"].is_null()
                && row["cleanup_errors"].as_array().is_some_and(Vec::is_empty)
                && integer(&row["owned_exit_code"], "owned exit")? == 0
                && row["cleanup"]["normal_finish"] == true
                && row["cleanup"]["config_restored"] == true,
            "native restore case is not normally closed"
        );
        let owner = integer(&row["live_actor"]["full_handle"], "owner handle")?;
        let mapped = mappings
            .iter()
            .filter(|m| m.target_entity == entity)
            .collect::<Vec<_>>();
        ensure!(
            mapped.len() == 1 && (0..0x8000).contains(&entity) && mapped[0].target_serial < 0x20000,
            "native restore recipient generation mapping is invalid"
        );
        let expected_owner = (mapped[0].target_serial as u64) << 15 | entity as u64;
        ensure!(
            owner >= 0 && owner as u64 == expected_owner,
            "native restore recipient generation differs from exact DEM lifetime"
        );
        ensure!(
            owner > 0
                && owner < u32::MAX as i64 - 1
                && owner & 0x7fff == entity as i64
                && row["live_actor"]["name"] == case["recorded_name"]
                && row["live_actor"]["model"] == case["expected_model"]
                && integer(&row["live_awp_identity"]["owner_full_handle"], "AWP owner")? == owner,
            "native restore fresh World7 owner/model join differs"
        );
        let raw = &row["words"]["raw"];
        ensure!(
            raw["schema"] == "owned-awp-phase-root-owner-body-operands.14188.v5"
                && raw["acceptance"] == false
                && raw["physical_acceptance"] == false
                && integer(&raw["native_function_calls"], "reader calls")? == 0
                && integer(&raw["process_memory_writes"], "reader writes")? == 0
                && integer(&raw["images"], "reader images")? == 0,
            "native restore raw reader scope differs"
        );
        let public_brackets = row["words"]["public_tick_bracket"]
            .as_array()
            .context("native restore external public bracket absent")?;
        ensure!(
            public_brackets.len() == 2,
            "native restore requires two external public holds"
        );
        for bracket in public_brackets {
            ensure!(
                integer(&bracket["tick"], "external public tick")? == tick as i64
                    && bracket["stable_reads"] == serde_json::json!([tick, tick]),
                "native restore external public hold differs"
            );
        }
        let obs = &raw["observation"];
        ensure!(
            obs["sampled_state_equal"] == true
                && obs["observations"].as_array().is_some_and(|r| r.len() == 3)
                && obs.get("public_demo_tick").is_some_and(Value::is_null)
                && obs["callback_phase_proven"] == false
                && obs["pose_or_visibility_accepted"] == false
                && obs["before"] == obs["after"],
            "native restore engine/sample bracket differs"
        );
        let sample = &obs["before"];
        ensure!(
            sample["original_sample_stable"] == true
                && sample["provider_chain_stable"] == true
                && sample["original_v1_before"] == sample["original_v1_after"],
            "native restore original sample differs"
        );
        let root = &sample["root_scene_operands"];
        ensure!(
            root["root_scene_chain_stable"] == true && root["before"] == root["after"],
            "native restore root bracket differs"
        );
        let bracket = &root["owner_body_operands"];
        ensure!(
            bracket["two_pass_equal"] == true && bracket["before"] == bracket["after"],
            "native restore owner body bracket differs"
        );
        let body = &bracket["before"];
        ensure!(
            integer(&body["owner_full_handle"], "body owner")? == owner
                && integer(&body["owner_identity"]["handle"], "identity owner")? == owner
                && body["owner_identity"]["valid"] == true
                && body["owner_identity"]["rtti"]["name"] == ".?AVC_CSPlayerPawn@@"
                && body["owner_model"] == case["expected_model"]
                && body["body_component_rtti"]["name"] == ".?AVCBodyComponentBaseAnimGraph@@"
                && integer(
                    &body["body_component_rtti"]["object_suboffset"],
                    "body suboffset"
                )? == 0
                && [
                    ".?AVCSkeletonInstance@@",
                    ".?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@"
                ]
                .contains(&body["scene_rtti"]["name"].as_str().unwrap_or(""))
                && integer(&body["scene_rtti"]["object_suboffset"], "scene suboffset")? == 0
                && body["scene_parent"] == "0x0"
                && integer(&body["bone_count"], "body bone count")? == 94
                && body["root_bone"]
                    == serde_json::json!({"name":"root_motion","index":0,"parent":-1,"valid":true}),
            "native restore SAS/body identity differs"
        );
        ensure!(
            root["render_output_basis_read"] == false
                && root["callback_phase_qualified"] == false
                && root["physical_acceptance"] == false
                && bracket["native_acceptance"] == false,
            "native restore incorrectly promotes transform scope"
        );
        let offsets = finite_words(&body["model_state_root_offsets_raw_hex"], 3, "XYZ")?;
        ensure!(
            offsets.iter().all(|v| v.to_bits() == 0),
            "native recipient root offsets are not explicit positive zero"
        );
        ensure!(
            body["model_state_root_offsets_f32"] == serde_json::json!([0.0, 0.0, 0.0]),
            "native restore typed offsets differ from raw bytes"
        );
        let angles = finite_words(&body["m_angRotation_raw_hex"], 3, "angles")?;
        let typed = body["m_angRotation_f32"]
            .as_array()
            .context("native restore typed angle absent")?;
        ensure!(
            typed.len() == 3
                && typed
                    .iter()
                    .zip(angles)
                    .all(|(a, b)| a.as_f64() == Some(b as f64)),
            "native restore typed angles differ from raw bytes"
        );
        finite_words(&body["evaluated_root_motion_raw_hex"], 8, "evaluated root")?;
        let reset = integer(&body["root_offset_reset_serial_u32"], "reset serial")?;
        ensure!(
            reset >= 0 && reset <= u32::MAX as i64,
            "native restore reset serial out of range"
        );
    }
    Ok(NativeBodyZeroRestore {
        candidate_sha256: candidate_sha256.to_owned(),
        scopes,
    })
}

pub fn borrow_generated_body_native_zero_exit(
    target: &[u8],
    donor: &[u8],
    mappings: &[BorrowedBodyMapping],
    restore_tick: i32,
    proof: &NativeBodyZeroRestore,
) -> Result<Vec<ScheduledFieldWrite>> {
    use sha2::{Digest, Sha256};
    ensure!(
        format!("{:X}", Sha256::digest(target)) == proof.candidate_sha256,
        "native restore proof belongs to another DEM"
    );
    let mut result = Vec::new();
    for map in mappings {
        ensure!(
            proof.scopes.contains(&(map.target_entity, restore_tick)),
            "native restore scope absent"
        );
        let tidx = index::DemoIndex::build(target)?;
        let tb = BoundaryBuilder::new(target, &tidx)?;
        let names = map
            .target_paths
            .iter()
            .map(|p| {
                Ok(field_name(super::generated_body::restore_leaf(
                    &tb.classes,
                    map.target_class,
                    p,
                )?)
                .rsplit('.')
                .next()
                .unwrap()
                .to_owned())
            })
            .collect::<Result<Vec<_>>>()?;
        ensure!(
            names.iter().collect::<BTreeSet<_>>().len() == 4
                && names.iter().any(|n| n == "m_angRotation"),
            "native reset needs all four unique body fields"
        );
        for (i, name) in names.iter().enumerate() {
            let angle = name == "m_angRotation";
            let one = BorrowedBodyMapping {
                donor_entity: if angle {
                    map.target_entity
                } else {
                    map.donor_entity
                },
                donor_class: if angle {
                    map.target_class
                } else {
                    map.donor_class
                },
                donor_serial: if angle {
                    map.target_serial
                } else {
                    map.donor_serial
                },
                target_entity: map.target_entity,
                target_class: map.target_class,
                target_serial: map.target_serial,
                donor_paths: vec![if angle {
                    map.target_paths[i].clone()
                } else {
                    map.donor_paths[i].clone()
                }],
                target_paths: vec![map.target_paths[i].clone()],
                ticks: vec![BorrowedBodyTick {
                    donor_tick: if angle {
                        restore_tick
                    } else {
                        map.ticks[0].donor_tick
                    },
                    target_tick: restore_tick,
                }],
            };
            result.extend(if angle {
                borrow_generated_body_state(target, target, &[one])?
            } else {
                borrow_baseline_root_zeros(target, donor, &[one])?
            });
        }
    }
    Ok(result)
}

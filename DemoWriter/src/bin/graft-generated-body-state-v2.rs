//! Exact body transfer with closed native zero-reset evidence; old borrower stays frozen.
use anyhow::{ensure, Context, Result};
use demo_writer::{BorrowedBodyMapping, ScheduledScalar};
use serde::Deserialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{io::Write, path::Path};

#[derive(Deserialize)]
struct Mapping {
    mappings: Vec<BorrowedBodyMapping>,
    restore_tick: i32,
}
fn digest(bytes: &[u8]) -> String {
    format!("{:X}", Sha256::digest(bytes))
}
fn pinned(path: &str, hash: &str) -> Result<Vec<u8>> {
    ensure!(
        hash.len() == 64 && hash.bytes().all(|c| c.is_ascii_hexdigit()),
        "pin is not a SHA256"
    );
    let bytes = std::fs::read(path).with_context(|| format!("read pinned input {path}"))?;
    ensure!(
        digest(&bytes) == hash.to_ascii_uppercase(),
        "pinned input changed: {path}"
    );
    Ok(bytes)
}
fn check_pointer(row: &Value) -> Result<()> {
    pinned(
        row["path"].as_str().context("evidence path absent")?,
        row["sha256"].as_str().context("evidence hash absent")?,
    )?;
    Ok(())
}
fn main() -> Result<()> {
    let a = std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(a.len()==9 && ["prepare","apply"].contains(&a[0].as_str()),
        "usage: graft-generated-body-state-v2 prepare|apply target.dem donor.dem mapping.json native-result.json RESULT_SHA native-plan.json PLAN_SHA new-output");
    let target = std::fs::read(&a[1])?;
    let donor = std::fs::read(&a[2])?;
    let mapping: Mapping = serde_json::from_slice(&std::fs::read(&a[3])?)?;
    ensure!(
        mapping.mappings.iter().all(|m| m
            .ticks
            .last()
            .is_some_and(|t| t.target_tick.checked_add(1) == Some(mapping.restore_tick))),
        "restore must immediately follow each mapped window"
    );
    let receipt: Value = serde_json::from_slice(&pinned(&a[4], &a[5])?)?;
    let plan: Value = serde_json::from_slice(&pinned(&a[6], &a[7])?)?;
    ensure!(
        receipt["plan_sha256"].as_str() == Some(a[7].to_ascii_uppercase().as_str())
            && Path::new(
                receipt["plan_path"]
                    .as_str()
                    .context("native result plan path absent")?
            )
            .canonicalize()?
                == Path::new(&a[6]).canonicalize()?,
        "native result does not bind this exact plan"
    );
    // Reopen every pinned producer/input and every case output. No caller boolean
    // can substitute for the actual closed native run, sessions and raw evidence.
    for (path, hash) in plan["inputs"]
        .as_object()
        .context("native plan inputs absent")?
    {
        pinned(path, hash.as_str().context("native input pin invalid")?)?;
    }
    for row in receipt["cases"].as_array().context("native cases absent")? {
        for key in ["words", "world_binding", "names"] {
            check_pointer(&row[key])?;
        }
        let words: Value = serde_json::from_slice(&pinned(
            row["words"]["path"].as_str().unwrap(),
            row["words"]["sha256"].as_str().unwrap(),
        )?)?;
        ensure!(
            words == row["words"]["raw"],
            "native raw words differ from archived producer output"
        );
        let cleanup = &row["cleanup"];
        let session: Value = serde_json::from_slice(&pinned(
            cleanup["session_path"]
                .as_str()
                .context("native session absent")?,
            cleanup["session_sha256"]
                .as_str()
                .context("native session hash absent")?,
        )?)?;
        ensure!(
            session["cs2_pid"].is_null()
                && session["cs2_exited"] == true
                && session["lookat_restored"] == true
                && session["pid_released"] == row["owner"]["cs2_pid"]
                && session["expected_process_start_utc_ticks"]
                    == row["owner"]["expected_process_start_utc_ticks"]
                && session["owner_token"] == row["owner"]["owner_token"]
                && session["demo_sha256_pin"] == row["owner"]["demo_sha256_pin"]
                && row["owner"]["owner_token_verified"] == true
                && row["owner"]["demo_sha256_pin"]
                    .as_str()
                    .is_some_and(|h| h.eq_ignore_ascii_case(&digest(&target))),
            "native session cleanup/owner/candidate not proved"
        );
        let world: Value = serde_json::from_slice(&pinned(
            row["world_binding"]["path"].as_str().unwrap(),
            row["world_binding"]["sha256"].as_str().unwrap(),
        )?)?;
        ensure!(
            world["schema"] == "owned-world-HUD-engine-pause-census.14188.v7"
                && world["acceptance"] == false,
            "native World7 scope differs"
        );
        let owner = &row["live_actor"]["full_handle"];
        for side in ["before", "after"] {
            let pawns = world[side]["player_pawns"]
                .as_array()
                .context("native World7 pawns absent")?;
            let owners = pawns
                .iter()
                .filter(|p| &p["pawn"]["handle"] == owner)
                .collect::<Vec<_>>();
            ensure!(
                owners.len() == 1
                    && owners[0]["pawn"]["valid"] == true
                    && owners[0]["pawn"]["index"] == row["case"]["source_pawn_index"]
                    && owners[0]["presentation"]["scene_model_name"]
                        == row["case"]["expected_model"],
                "native World7 exact pawn/model join differs"
            );
            let body = &row["words"]["raw"]["observation"]["before"]["root_scene_operands"]
                ["owner_body_operands"]["before"];
            ensure!(
                body["owner_identity"]["entity"] == owners[0]["pawn"]["entity"]
                    && body["owner_identity"]["identity"] == owners[0]["pawn"]["identity"],
                "native body/World7 entity pointers differ"
            );
            let weapons = world[side]["world_weapons"]
                .as_array()
                .context("native World7 weapons absent")?;
            let awps = weapons
                .iter()
                .filter(|w| w["identity"]["handle"] == row["live_awp_identity"]["full_handle"])
                .collect::<Vec<_>>();
            ensure!(
                awps.len() == 1
                    && awps[0]["identity"]["valid"] == true
                    && &awps[0]["presentation"]["owner_handle"] == owner,
                "native World7 exact AWP owner generation join differs"
            );
        }
    }
    let proof = demo_writer::qualify_native_body_zero_restore(
        &receipt,
        &plan,
        &digest(&target),
        &mapping.mappings,
        mapping.restore_tick,
    )?;
    let mut writes = demo_writer::borrow_generated_body_state(&target, &donor, &mapping.mappings)?;
    writes.extend(demo_writer::borrow_generated_body_native_zero_exit(
        &target,
        &donor,
        &mapping.mappings,
        mapping.restore_tick,
        &proof,
    )?);
    let rows=writes.iter().map(|w|match &w.value {ScheduledScalar::BorrowedBody(v)=>serde_json::json!({"tick":w.tick,"entity":w.entity_id,"class_id":w.class_id,"serial":w.serial,"field_path":w.field_path,"field_name":v.field_name(),"wire_bits":v.wire_hex()}),_=>unreachable!()}).collect::<Vec<_>>();
    ensure!(!Path::new(&a[8]).exists(), "output exists");
    if a[0] == "prepare" {
        let native_boundaries=receipt["cases"].as_array().unwrap().iter().map(|r|serde_json::json!({"case":r["case"],"live_actor":r["live_actor"],"public_tick_bracket":r["words"]["public_tick_bracket"],"body_operands":r["words"]["raw"]["observation"]["before"]["root_scene_operands"]["owner_body_operands"]})).collect::<Vec<_>>();
        let report = serde_json::json!({"schema":"generated-body-state-preparation.v2","native_execution":false,"acceptance_passed":false,"DEM_written":false,"target_sha256":digest(&target),"donor_sha256":digest(&donor),"mapping_sha256":digest(&std::fs::read(&a[3])?),"native_result":{"path":a[4],"sha256":a[5]},"native_plan":{"path":a[6],"sha256":a[7]},"native_boundaries":native_boundaries,"restore_tick":mapping.restore_tick,"recipient_restore_available":true,"restore_qualification":"native XYZ positive zero at both boundaries; exact recipient resident yaw; compatible actual donor class-baseline zero Bits","absent_default_is_not_zero":true,"borrowed_writes":rows});
        let mut f = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&a[8])?;
        f.write_all(serde_json::to_string_pretty(&report)?.as_bytes())?;
        println!("prepared {} exact writes; no DEM changed", writes.len());
    } else {
        let (output, count) =
            demo_writer::apply_scheduled_entity_writes_with_create(&target, writes, true)?;
        let mut f = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&a[8])?;
        f.write_all(&output)?;
        println!(
            "applied {count} exact generated body writes; {} -> {} bytes",
            target.len(),
            output.len()
        );
    }
    Ok(())
}

//! Prepare or apply exact donor body state. A recipient-resident exit is mandatory for apply.
use anyhow::{bail, ensure, Context, Result};
use demo_writer::{BorrowedBodyMapping, BorrowedBodyTick, ScheduledScalar};
use serde::Deserialize;
use std::io::Write;

#[derive(Deserialize)]
struct Plan {
    mappings: Vec<BorrowedBodyMapping>,
    restore_tick: i32,
}

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(args.len()==5 && (args[0]=="prepare" || args[0]=="apply"),
        "usage: graft-generated-body-state prepare|apply <target.dem> <donor.dem> <mapping.json> <new-output>");
    let target = std::fs::read(&args[1]).context("read target DEM")?;
    let donor = std::fs::read(&args[2]).context("read donor DEM")?;
    let plan: Plan = serde_json::from_slice(&std::fs::read(&args[3])?)?;
    ensure!(
        plan.mappings.iter().all(|m| m
            .ticks
            .last()
            .is_some_and(|t| t.target_tick.checked_add(1) == Some(plan.restore_tick))),
        "restore tick must be exactly after each mapped window"
    );
    let mut writes = demo_writer::borrow_generated_body_state(&target, &donor, &plan.mappings)?;
    let restores = plan
        .mappings
        .iter()
        .map(|m| BorrowedBodyMapping {
            donor_entity: m.target_entity,
            donor_class: m.target_class,
            donor_serial: m.target_serial,
            target_entity: m.target_entity,
            target_class: m.target_class,
            target_serial: m.target_serial,
            donor_paths: m.target_paths.clone(),
            target_paths: m.target_paths.clone(),
            ticks: vec![BorrowedBodyTick {
                donor_tick: plan.restore_tick,
                target_tick: plan.restore_tick,
            }],
        })
        .collect::<Vec<_>>();
    let restored = demo_writer::borrow_generated_body_state(&target, &target, &restores);
    if args[0] == "prepare" {
        let rows=writes.iter().map(|w|match &w.value {
            ScheduledScalar::BorrowedBody(v)=>serde_json::json!({"tick":w.tick,"entity":w.entity_id,"class_id":w.class_id,
                "serial":w.serial,"field_path":w.field_path,"field_name":v.field_name(),"wire_bits":v.wire_hex()}),
            _=>unreachable!(),
        }).collect::<Vec<_>>();
        let report = serde_json::json!({"schema":"generated-body-state-preparation.v1","native_execution":false,
            "acceptance_passed":false,"DEM_written":false,"borrowed_writes":rows,"restore_tick":plan.restore_tick,
            "recipient_restore_available":restored.is_ok(),"restore_error":restored.err().map(|e|format!("{e:#}")),
            "absent_default_is_not_zero":true});
        let mut file = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&args[4])?;
        file.write_all(serde_json::to_string_pretty(&report)?.as_bytes())?;
        println!(
            "prepared {} exact borrowed writes; no DEM changed",
            writes.len()
        );
    } else {
        match restored {Ok(exit)=>writes.extend(exit),Err(error)=>bail!("recipient exit is not explicitly resident; native/default reset qualification required: {error:#}")}
        let (output, count) =
            demo_writer::apply_scheduled_entity_writes_with_create(&target, writes, true)?;
        let mut file = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&args[4])?;
        file.write_all(&output)?;
        println!(
            "applied {count} generated body writes with explicit recipient exit; {} -> {} bytes",
            target.len(),
            output.len()
        );
    }
    Ok(())
}

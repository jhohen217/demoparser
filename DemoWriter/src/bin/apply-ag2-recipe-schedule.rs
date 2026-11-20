//! Apply a source-pinned AG2 slot and payload schedule to one pawn's existing deltas.
use anyhow::{ensure, Context, Result};
use demo_writer::{
    audit_restore_entity_fields, seed_restore_pose_fields, EntityFieldAuditQuery, RestorePoseSeed,
};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::io::Write;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Layout {
    body: i32,
    slots: i32,
    active: i32,
    dynamic: i32,
    version: i32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Frame {
    tick: i32,
    slot: u32,
    payload: Vec<u8>,
    slots: Vec<Vec<u8>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Schedule {
    base_sha256: String,
    pawn: i32,
    serial: u32,
    class_id: u32,
    layout: Layout,
    frames: Vec<Frame>,
}

fn make_seed(demo: &[u8], s: Schedule) -> Result<RestorePoseSeed> {
    ensure!(
        format!("{:X}", Sha256::digest(demo)) == s.base_sha256,
        "base demo hash differs"
    );
    ensure!(
        (1..16384).contains(&s.pawn) && s.serial > 0,
        "invalid scheduled pawn generation"
    );
    ensure!(
        !s.frames.is_empty() && s.frames.len() <= 8192,
        "bounded nonempty schedule required"
    );
    let layout = s.layout;
    let slots = vec![layout.body, layout.slots, 0, 0];
    let dynamic = vec![layout.body, layout.dynamic, 0];
    let active_path = vec![layout.body, layout.active];
    let version_path = vec![layout.body, layout.version];
    let paths = [
        (&slots, ".m_topology"),
        (&dynamic, ".m_SerializePoseRecipeAG2Dynamic"),
        (&active_path, ".m_nSerializePoseRecipeAG2ActiveSlot"),
        (&version_path, ".m_nSerializePoseRecipeVersionAG2"),
    ];
    ensure!(
        paths.iter().all(|(path, _)| path.iter().all(|i| *i >= 0)),
        "invalid schedule schema paths"
    );
    ensure!(
        s.frames.windows(2).all(|w| w[0].tick < w[1].tick),
        "schedule ticks must increase"
    );
    let first = s.frames.first().context("first pose frame")?;
    let fields = audit_restore_entity_fields(
        demo,
        vec![EntityFieldAuditQuery {
            tick: first.tick,
            entity_id: s.pawn,
            class_id: s.class_id,
            serial: s.serial,
            field_paths: paths.iter().map(|(path, _)| (*path).clone()).collect(),
        }],
    )?;
    for (path, name) in paths {
        ensure!(
            fields.iter().any(|f| f.field_path == *path
                && f.field_name.ends_with(name)
                && f.value != "<absent/default>"),
            "missing resident schedule field {name}"
        );
    }
    let version = fields
        .iter()
        .find(|f| f.field_path == [layout.body, layout.version])
        .context("resident recipe version")?;
    ensure!(
        version.value == "I32(2)",
        "only an existing v2 recipe stream is supported"
    );

    let mut tables = BTreeMap::new();
    let mut active = BTreeMap::new();
    let mut payloads = BTreeMap::new();
    for frame in s.frames {
        ensure!(
            frame.tick >= 2
                && !frame.slots.is_empty()
                && frame.slots.len() <= 128
                && (frame.slot as usize) < frame.slots.len()
                && (4..=512).contains(&frame.payload.len()),
            "invalid recipe frame at {}",
            frame.tick
        );
        if tables.values().next_back() != Some(&frame.slots) {
            ensure!(
                frame
                    .slots
                    .iter()
                    .all(|blob| !blob.is_empty() && blob.len() <= 128),
                "invalid topology pool at {}",
                frame.tick
            );
            tables.insert(frame.tick, frame.slots);
        }
        active.insert(frame.tick, frame.slot);
        payloads.insert(frame.tick, frame.payload);
    }
    let (&first_tick, first_slots) = tables.first_key_value().context("first topology pool")?;
    let last_tick = *payloads.last_key_value().context("last recipe payload")?.0;
    Ok(RestorePoseSeed {
        entity_id: s.pawn,
        class_id: s.class_id,
        serial: Some(s.serial),
        body_path: layout.body,
        slots_field: layout.slots,
        active_slot_field: layout.active,
        dynamic_field: layout.dynamic,
        version_field: layout.version,
        context_field: 0,
        topology: first_slots[active[&first_tick] as usize].clone(),
        dynamic: payloads[&first_tick].clone(),
        emit_shape: true,
        emit_topology: false,
        emit_version: false,
        emit_context: false,
        seed_on_create: false,
        recipe_version: 2,
        context_iteration: 0,
        dynamic_tick_offset: None,
        refresh_dynamic_on_update: true,
        refresh_window: Some((first_tick, last_tick)),
        donor_ticks_only: true,
        sampler_advance: None,
        donor_dynamic_by_tick: payloads,
        donor_topologies: Vec::new(),
        donor_slot_by_tick: active,
        preserved_slot_topologies: Vec::new(),
        donor_slot_tables: tables,
        suppress_legacy_predicted: false,
    })
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    ensure!(
        args.len() == 3,
        "usage: apply-ag2-recipe-schedule <demo-in> <schedule.json> <demo-out>"
    );
    let demo = std::fs::read(&args[0]).context("read base demo")?;
    let schedule: Schedule =
        serde_json::from_slice(&std::fs::read(&args[1])?).context("read recipe schedule")?;
    let count = schedule.frames.len();
    let (output, changed) = seed_restore_pose_fields(&demo, make_seed(&demo, schedule)?)?;
    ensure!(
        changed == count,
        "each scheduled label must affect exactly one existing pawn delta"
    );
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&args[2])?;
    file.write_all(&output)?;
    println!("Wrote {changed} scheduled AG2 recipe updates");
    Ok(())
}

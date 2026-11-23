//! Apply a complete body recipe stream to a schema-bound existing pawn.
use anyhow::{ensure, Context, Result};
use demo_writer::{audit_restore_entity_fields, EntityFieldAuditQuery, RestorePoseSeed};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs, io::Write};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Schedule {
    base_demo_sha256: String,
    pawn: i32,
    serial: u32,
    server_tick_origin: i32,
    frames: Vec<Publication>,
    layout: Option<Layout>,
    create: Option<CreateState>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct CreateState {
    recipe_version: u32,
    context_iteration: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Layout {
    class_id: u32,
    body: i32,
    slots: i32,
    dynamic: i32,
    active: i32,
    version: i32,
    context: i32,
}

impl Layout {
    fn verify(&self, input: &[u8], schedule: &Schedule) -> Result<()> {
        let paths = [
            (vec![self.body, self.slots, 0, 0], ".m_topology"),
            (
                vec![self.body, self.dynamic, 0],
                ".m_SerializePoseRecipeAG2Dynamic",
            ),
            (
                vec![self.body, self.active],
                ".m_nSerializePoseRecipeAG2ActiveSlot",
            ),
            (
                vec![self.body, self.version],
                ".m_nSerializePoseRecipeVersionAG2",
            ),
            (
                vec![self.body, self.context],
                ".m_nServerSerializationContextIteration",
            ),
        ];
        let first = schedule.frames.first().context("empty body stream")?;
        let fields = audit_restore_entity_fields(
            input,
            vec![EntityFieldAuditQuery {
                tick: first.label,
                entity_id: schedule.pawn,
                serial: schedule.serial,
                class_id: self.class_id,
                field_paths: paths.iter().map(|(path, _)| path.clone()).collect(),
            }],
        )?;
        for (path, suffix) in paths {
            ensure!(
                fields.iter().any(|field| field.field_path == path
                    && field
                        .field_name
                        .starts_with("CCSPlayerPawn.CBodyComponentBaseAnimGraph.")
                    && field.field_name.ends_with(suffix)),
                "body schedule field differs: {suffix}"
            );
        }
        Ok(())
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Publication {
    label: i32,
    active_slot: u32,
    topology_pool: Vec<String>,
    payload: String,
    server_tick: Option<i32>,
}

fn hex_bytes(text: &str) -> Result<Vec<u8>> {
    ensure!(
        text.len() % 2 == 0 && text.len() <= 2048,
        "invalid hex extent"
    );
    ensure!(
        text.bytes().all(|b| b.is_ascii_hexdigit()),
        "invalid hex bytes"
    );
    (0..text.len())
        .step_by(2)
        .map(|n| Ok(u8::from_str_radix(&text[n..n + 2], 16)?))
        .collect()
}

fn prepare(schedule: Schedule) -> Result<RestorePoseSeed> {
    ensure!(
        schedule.frames.len() <= 4096,
        "bounded body stream required"
    );
    ensure!(
        (1..0x3fff).contains(&schedule.pawn) && schedule.serial < (1 << 17),
        "invalid pawn generation"
    );
    if let Some(create) = &schedule.create {
        ensure!(
            schedule.layout.is_some()
                && matches!(create.recipe_version, 2 | 65539)
                && (1..=i32::MAX as u32).contains(&create.context_iteration),
            "create recipes require an explicit schema, version and context iteration"
        );
    }
    let mut tables = BTreeMap::new();
    let mut active = BTreeMap::new();
    let mut dynamics = BTreeMap::new();
    let mut previous_pool = Vec::new();
    let mut previous_label: Option<i32> = None;
    for frame in schedule.frames {
        let label = frame.label;
        if schedule.create.is_some() {
            ensure!(
                label >= 0 && previous_label.is_none_or(|last| last < label),
                "create publications require strictly increasing nonnegative labels"
            );
        } else {
            ensure!(
                label > 0
                    && frame.server_tick.is_none()
                    && previous_label.is_none_or(|last| last.checked_add(1) == Some(label)),
                "ordinary publications require consecutive positive labels and the common clock"
            );
        }
        let slot_count = frame.topology_pool.len();
        ensure!(
            (if schedule.create.is_some() {
                (1..=16).contains(&slot_count)
            } else {
                slot_count == 16
            }) && (frame.active_slot as usize) < slot_count,
            "invalid topology pool"
        );
        let pool = frame
            .topology_pool
            .iter()
            .map(|hex| hex_bytes(hex))
            .collect::<Result<Vec<_>>>()?;
        ensure!(
            !pool[frame.active_slot as usize].is_empty(),
            "active topology is empty at {label}"
        );
        let payload = hex_bytes(&frame.payload)?;
        ensure!(
            (4..=512).contains(&payload.len()),
            "unsupported payload width at {label}"
        );
        let expected_tick = if schedule.create.is_some() {
            frame
                .server_tick
                .filter(|tick| *tick > 0)
                .context("missing recorded create server tick")?
        } else {
            schedule
                .server_tick_origin
                .checked_add(label)
                .context("server tick overflow")?
        };
        ensure!(
            payload[..4] == expected_tick.to_le_bytes(),
            "payload clock differs at {label}"
        );
        if pool != previous_pool {
            previous_pool = pool.clone();
            tables.insert(label, pool);
        }
        dynamics.insert(label, payload);
        active.insert(label, frame.active_slot);
        previous_label = Some(label);
    }
    let (&first, first_payload) = dynamics.first_key_value().context("empty body stream")?;
    let last = previous_label.context("missing last label")?;
    let layout = schedule.layout.unwrap_or(Layout {
        class_id: 38,
        body: 9,
        slots: 32,
        dynamic: 33,
        active: 34,
        version: 35,
        context: 37,
    });
    let create = schedule.create;
    Ok(RestorePoseSeed {
        entity_id: schedule.pawn,
        serial: Some(schedule.serial),
        class_id: layout.class_id,
        body_path: layout.body,
        slots_field: layout.slots,
        dynamic_field: layout.dynamic,
        active_slot_field: layout.active,
        version_field: layout.version,
        context_field: layout.context,
        topology: tables[&first][active[&first] as usize].clone(),
        dynamic: first_payload.clone(),
        emit_shape: true,
        emit_topology: false,
        emit_version: create.is_some(),
        emit_context: create.is_some(),
        seed_on_create: create.is_some(),
        recipe_version: create.as_ref().map_or(2, |state| state.recipe_version),
        context_iteration: create.as_ref().map_or(2, |state| state.context_iteration),
        dynamic_tick_offset: None,
        refresh_dynamic_on_update: create.is_none(),
        refresh_window: Some((first, last)),
        donor_ticks_only: true,
        sampler_advance: None,
        donor_dynamic_by_tick: dynamics,
        donor_topologies: Vec::new(),
        donor_slot_by_tick: active,
        preserved_slot_topologies: Vec::new(),
        donor_slot_tables: tables,
        suppress_legacy_predicted: false,
    })
}

fn main() -> Result<()> {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    ensure!(
        args.len() == 3,
        "usage: write-compiled-body-stream-v1 <input> <schedule.json> <output>"
    );
    let schedule: Schedule = serde_json::from_slice(&fs::read(&args[1])?)?;
    let input = fs::read(&args[0])?;
    ensure!(
        format!("{:X}", Sha256::digest(&input)) == schedule.base_demo_sha256,
        "receiver demo hash differs"
    );
    if let Some(layout) = &schedule.layout {
        layout.verify(&input, &schedule)?;
    }
    let count = schedule.frames.len();
    let seed = prepare(schedule)?;
    let (output, written) = demo_writer::seed_restore_pose_fields(&input, seed)?;
    ensure!(
        written == count,
        "expected {count} publications, wrote {written}"
    );
    fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&args[2])?
        .write_all(&output)?;
    println!("applied {written} compiled body recipes");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn publication(label: i32, size: usize) -> Publication {
        let mut payload = vec![0; size];
        payload[..4].copy_from_slice(&(5701 + label).to_le_bytes());
        let mut pool = vec![String::new(); 16];
        pool[2] = "abc1".into();
        Publication {
            label,
            active_slot: 2,
            topology_pool: pool,
            payload: payload.iter().map(|byte| format!("{byte:02X}")).collect(),
            server_tick: None,
        }
    }

    fn schedule(frames: Vec<Publication>) -> Schedule {
        Schedule {
            base_demo_sha256: String::new(),
            pawn: 769,
            serial: 728,
            server_tick_origin: 5701,
            frames,
            layout: None,
            create: None,
        }
    }

    #[test]
    fn preserves_variable_width_and_only_records_actual_pool_changes() {
        let seed = prepare(schedule(vec![publication(15, 27), publication(16, 103)])).unwrap();
        assert_eq!(seed.donor_dynamic_by_tick[&15].len(), 27);
        assert_eq!(seed.donor_dynamic_by_tick[&16].len(), 103);
        assert_eq!(seed.donor_slot_tables.len(), 1);
        assert_eq!(seed.donor_slot_by_tick[&16], 2);
        assert!(!seed.seed_on_create);
    }

    #[test]
    fn rejects_missing_labels_and_bad_clock_words() {
        assert!(prepare(schedule(vec![publication(15, 27), publication(17, 27)])).is_err());
        let mut frame = publication(15, 27);
        frame.label += 1;
        assert!(prepare(schedule(vec![frame])).is_err());
    }

    #[test]
    fn opening_create_and_checkpoint_use_the_same_recorded_clock() {
        let mut first = publication(1, 27);
        first.label = 0;
        first.server_tick = Some(5702);
        let mut checkpoint = publication(1, 27);
        checkpoint.server_tick = Some(5702);
        let mut opening = schedule(vec![first, checkpoint]);
        opening.layout = Some(Layout {
            class_id: 41,
            body: 12,
            slots: 58,
            dynamic: 59,
            active: 60,
            version: 61,
            context: 63,
        });
        opening.create = Some(CreateState {
            recipe_version: 2,
            context_iteration: 21,
        });
        let seed = prepare(opening).unwrap();
        assert!(seed.seed_on_create && seed.emit_version && seed.emit_context);
        assert!(!seed.refresh_dynamic_on_update);
        assert_eq!(seed.context_iteration, 21);
        assert_eq!(
            seed.donor_dynamic_by_tick[&0],
            seed.donor_dynamic_by_tick[&1]
        );
    }
}

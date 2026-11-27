//! Experimental 14055 pawn recipe seed for native playback diagnosis.
use anyhow::{bail, ensure, Context, Result};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::io::Write;
use std::path::Path;

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() == 5 && args[3] == "current-slot-stream" {
        return slot_stream(&args);
    }
    if args.len() < 4 || args.len() > 5 {
        bail!("usage: restore-pose <grafted-demo-in> <demo-out> <pawn-entity-id> <mode> [donor-schedule.json]");
    }
    let demo = std::fs::read(&args[0])?;
    let entity_id = args[2].parse::<i32>()?;
    let mode = args[3].as_str();
    if ![
        "shape",
        "version",
        "context",
        "shape-context",
        "shape-version",
        "all",
        "all-drop-pred",
        "current",
        "current-no-topology",
        "current-tick-updates",
        "current-tick-window",
        "current-tick-window-sampler",
        "current-donor-window",
        "current-donor-transitions",
        "current-recipe-values",
        "current-recipe-slot-values",
        "current-pinned-slot-replacement",
        "current-slot-stream",
    ]
    .contains(&mode)
    {
        bail!("unknown mode: {mode}");
    }
    let donor_mode = matches!(
        mode,
        "current-donor-window"
            | "current-donor-transitions"
            | "current-recipe-values"
            | "current-recipe-slot-values"
            | "current-pinned-slot-replacement"
    );
    let pinned_slots = mode == "current-pinned-slot-replacement";
    let values_only = mode == "current-recipe-values";
    let sparse_slot_values = mode == "current-recipe-slot-values";
    ensure!(
        donor_mode == (args.len() == 5),
        "donor schedule is required only for donor modes"
    );
    let mut donor_dynamic_by_tick = BTreeMap::new();
    let mut donor_slot_by_tick = BTreeMap::new();
    let mut donor_topologies = Vec::new();
    let mut donor_topology = None;
    let mut preserved_slot_topologies = Vec::new();
    let mut target_serial = None;
    let mut donor_window = None;
    let mut target_class_id = 41u32;
    let mut target_tick_offset = 113_627i32;
    let mut target_body_path = 12i32;
    let mut target_dynamic_field = 59i32;
    if donor_mode {
        let schedule: serde_json::Value = serde_json::from_slice(&std::fs::read(&args[4])?)?;
        if pinned_slots || !schedule["base_demo_sha256"].is_null() {
            let expected = schedule["base_demo_sha256"]
                .as_str()
                .context("donor schedule base_demo_sha256")?;
            ensure!(
                expected.len() == 64 && expected.bytes().all(|byte| byte.is_ascii_hexdigit()),
                "donor schedule base_demo_sha256 must be 64 hexadecimal characters"
            );
            let actual = format!("{:X}", Sha256::digest(&demo));
            ensure!(
                actual.eq_ignore_ascii_case(expected),
                "donor schedule base demo SHA-256 mismatch: expected {expected}, found {actual}"
            );
        }
        if let Some(class_id) = schedule["class_id"].as_u64() {
            target_class_id = u32::try_from(class_id)?;
        }
        if let Some(offset) = schedule["target_tick_offset"].as_i64() {
            target_tick_offset = i32::try_from(offset)?;
        }
        if let Some(path) = schedule["body_path"].as_i64() {
            target_body_path = i32::try_from(path)?;
        }
        if let Some(path) = schedule["dynamic_field"].as_i64() {
            target_dynamic_field = i32::try_from(path)?;
        }
        if pinned_slots {
            ensure!(
                schedule["target_pawn"].as_i64() == Some(entity_id.into()),
                "pinned schedule target_pawn differs from CLI pawn"
            );
            target_serial = Some(u32::try_from(
                schedule["target_serial"]
                    .as_u64()
                    .context("pinned schedule target_serial")?,
            )?);
        }
        let decode = |raw: &str| -> Result<Vec<u8>> {
            ensure!(raw.len() % 2 == 0, "odd-length donor hex");
            (0..raw.len())
                .step_by(2)
                .map(|at| Ok(u8::from_str_radix(&raw[at..at + 2], 16)?))
                .collect()
        };
        if pinned_slots {
            let preserved = schedule["preserved_slots_hex"]
                .as_array()
                .context("pinned preserved_slots_hex")?;
            let appended = schedule["appended_slots_hex"]
                .as_array()
                .context("pinned appended_slots_hex")?;
            ensure!(
                !preserved.is_empty() && !appended.is_empty(),
                "pinned schedule requires preserved and appended slots"
            );
            for value in preserved {
                preserved_slot_topologies.push(decode(
                    value.as_str().context("pinned preserved slot hex")?,
                )?);
            }
            donor_topologies = preserved_slot_topologies.clone();
            for value in appended {
                donor_topologies.push(decode(value.as_str().context("pinned appended slot hex")?)?);
            }
            ensure!(
                donor_topologies.iter().all(|topology| !topology.is_empty()),
                "pinned slot topology is empty"
            );
            let distinct = donor_topologies
                .iter()
                .collect::<std::collections::BTreeSet<_>>();
            ensure!(
                distinct.len() == donor_topologies.len(),
                "pinned slot pool contains duplicate topologies"
            );
        }
        let topology = if mode == "current-donor-window" {
            decode(
                schedule["topology_hex"]
                    .as_str()
                    .context("donor topology_hex")?,
            )?
        } else {
            Vec::new()
        };
        let sequence = if topology.is_empty() {
            None
        } else {
            Some(demo_writer::poserecipe::topology(&topology).context("invalid donor topology")?)
        };
        let frames = schedule["frames"].as_array().context("donor frames")?;
        ensure!(!frames.is_empty(), "empty donor schedule");
        let mut previous_tick = None;
        for frame in frames {
            let tick = i32::try_from(frame["target_tick"].as_i64().context("donor target_tick")?)?;
            if let Some(previous) = previous_tick {
                ensure!(
                    tick > previous,
                    "donor target ticks must increase without duplicates"
                );
            }
            previous_tick = Some(tick);
            let frame_sequence = if matches!(
                mode,
                "current-donor-transitions"
                    | "current-recipe-values"
                    | "current-recipe-slot-values"
                    | "current-pinned-slot-replacement"
            ) {
                let frame_topology = decode(
                    frame["topology_hex"]
                        .as_str()
                        .context("donor frame topology_hex")?,
                )?;
                let sequence = demo_writer::poserecipe::topology(&frame_topology)
                    .context("invalid donor frame topology")?;
                let slot = if let Some(index) = donor_topologies
                    .iter()
                    .position(|existing| existing == &frame_topology)
                {
                    index
                } else if pinned_slots {
                    bail!("pinned frame tick {tick} uses a topology outside the pinned slot pool");
                } else {
                    let index = donor_topologies.len();
                    donor_topologies.push(frame_topology);
                    index
                };
                if pinned_slots {
                    let declared =
                        usize::try_from(frame["slot"].as_u64().context("pinned frame slot")?)?;
                    ensure!(
                        declared == slot,
                        "pinned frame tick {tick} declares slot {declared}, expected {slot}"
                    );
                    donor_slot_by_tick.insert(tick, u32::try_from(slot)?);
                } else if sparse_slot_values {
                    let existing_slot = u32::try_from(
                        frame["existing_slot"]
                            .as_u64()
                            .context("sparse frame existing_slot")?,
                    )?;
                    donor_slot_by_tick.insert(tick, existing_slot);
                } else if !values_only {
                    donor_slot_by_tick.insert(tick, u32::try_from(slot)?);
                }
                sequence
            } else {
                sequence.clone().unwrap()
            };
            let dynamic = decode(frame["dynamic_hex"].as_str().context("donor dynamic_hex")?)?;
            ensure!(
                demo_writer::poserecipe::samplers(&frame_sequence, &dynamic).is_some(),
                "invalid donor dynamic at tick {tick}"
            );
            ensure!(
                matches!(dynamic.len(), 32 | 64 | 96 | 128),
                "unsupported donor payload width {} at tick {tick}",
                dynamic.len()
            );
            ensure!(
                donor_dynamic_by_tick.insert(tick, dynamic).is_none(),
                "duplicate donor tick {tick}"
            );
        }
        donor_window = Some((
            *donor_dynamic_by_tick.first_key_value().unwrap().0,
            *donor_dynamic_by_tick.last_key_value().unwrap().0,
        ));
        if pinned_slots {
            let exit_policy = schedule["exit_policy"]
                .as_str()
                .context("pinned exit_policy")?;
            let valid_window = match exit_policy {
                "35_only_requires_exit_validation" => {
                    donor_window == Some((777, 811)) && donor_dynamic_by_tick.len() == 35
                }
                "donor_recovery_812_813_restore_v16_814" => {
                    donor_window == Some((777, 814))
                        && donor_dynamic_by_tick.len() == 38
                        && donor_slot_by_tick.get(&814) == Some(&2)
                }
                _ => false,
            };
            ensure!(entity_id == 213 && target_class_id == 41 && target_serial == Some(914)
                && target_body_path == 12 && target_dynamic_field == 59
                && target_tick_offset == 113_627 && valid_window,
                "pinned Stage-4 graft requires pawn 213 serial 914 and an approved bounded exit policy");
            ensure!(
                donor_dynamic_by_tick
                    .keys()
                    .copied()
                    .eq(777..=donor_window.unwrap().1),
                "pinned Stage-4 graft has a missing or extra tick"
            );
        }
        donor_topology = Some(if donor_topologies.is_empty() {
            topology
        } else {
            donor_topologies[0].clone()
        });
    }
    // The original modes use values recorded in protocol-14181 headtracking
    // at tick 1. `current` uses a protocol-14182 TV recording at tick 1.
    // The target 14055 serializer has the modern field set appended
    // under body component 12 (the source used component 9).
    let current = mode.starts_with("current");
    let seed = demo_writer::RestorePoseSeed {
        entity_id,
        class_id: target_class_id,
        serial: target_serial,
        body_path: target_body_path,
        slots_field: 58,
        active_slot_field: 60,
        dynamic_field: target_dynamic_field,
        version_field: 61,
        context_field: 63,
        topology: if let Some(topology) = donor_topology {
            topology
        } else if current {
            vec![0xf3, 0x10, 0x10, 0x12, 0x94, 0xe6, 0x58, 0x0a]
        } else {
            vec![0xc3, 0x10, 0x10, 0x52, 0x04]
        },
        dynamic: if let Some((_, dynamic)) = donor_dynamic_by_tick.first_key_value() {
            dynamic.clone()
        } else if current {
            vec![
                149, 0, 0, 0, 39, 3, 0, 56, 12, 0, 240, 63, 0, 104, 1, 32, 248, 31, 0, 4, 128, 17,
                128, 0, 255, 0, 128, 2, 0, 3, 0, 0,
            ]
        } else {
            vec![
                35, 1, 0, 0, 39, 3, 0, 92, 9, 0, 240, 63, 0, 2, 144, 65, 0, 0, 128, 63, 186, 44,
                200, 74, 224, 84, 142, 66, 73, 198, 75, 63,
            ]
        },
        emit_shape: current || mode.contains("shape") || mode.starts_with("all"),
        emit_topology: !values_only && !sparse_slot_values && mode != "current-no-topology",
        emit_version: !pinned_slots
            && !values_only
            && !sparse_slot_values
            && (current || mode.contains("version") || mode.starts_with("all")),
        emit_context: !pinned_slots
            && !values_only
            && !sparse_slot_values
            && (current || mode.contains("context") || mode.starts_with("all")),
        seed_on_create: !values_only && !sparse_slot_values,
        recipe_version: if current { 3 } else { 2 },
        context_iteration: if current { 2 } else { 1 },
        dynamic_tick_offset: if current {
            Some(target_tick_offset)
        } else {
            None
        },
        refresh_dynamic_on_update: matches!(
            mode,
            "current-tick-updates"
                | "current-tick-window"
                | "current-tick-window-sampler"
                | "current-donor-window"
                | "current-donor-transitions"
                | "current-recipe-values"
                | "current-recipe-slot-values"
                | "current-pinned-slot-replacement"
        ),
        refresh_window: donor_window.or_else(|| {
            matches!(mode, "current-tick-window" | "current-tick-window-sampler")
                .then_some((3842, 3875))
        }),
        donor_ticks_only: donor_mode,
        sampler_advance: (mode == "current-tick-window-sampler").then_some((115, 3842, 162)),
        donor_dynamic_by_tick,
        donor_topologies,
        donor_slot_by_tick,
        preserved_slot_topologies,
        donor_slot_tables: BTreeMap::new(),
        suppress_legacy_predicted: mode == "all-drop-pred",
    };
    let (output, seeds) = demo_writer::seed_restore_pose_fields(&demo, seed)?;
    let path = Path::new(&args[1]);
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .with_context(|| format!("create {}", path.display()))?;
    file.write_all(&output)?;
    println!(
        "seeded {seeds} pawn updates; {} -> {} bytes",
        demo.len(),
        output.len()
    );
    Ok(())
}

/// Whole-window graft of a same-build donor's recipe stream: slot table changes, active slot
/// and dynamic payload per tick. Schedule (JSON): base_demo_sha256, target_pawn, target_serial,
/// class_id, body_path, dynamic_field, target_tick_offset, slot_tables [{tick, slots:[hex]}],
/// frames [{target_tick, active_slot, dynamic_hex}] on ticks where the pawn has an update.
fn slot_stream(args: &[String]) -> Result<()> {
    let demo = std::fs::read(&args[0])?;
    let entity_id = args[2].parse::<i32>()?;
    let schedule: serde_json::Value = serde_json::from_slice(&std::fs::read(&args[4])?)?;
    let expected = schedule["base_demo_sha256"]
        .as_str()
        .context("base_demo_sha256")?;
    let actual = format!("{:X}", Sha256::digest(&demo));
    ensure!(
        actual.eq_ignore_ascii_case(expected),
        "slot-stream base demo SHA-256 mismatch: expected {expected}, found {actual}"
    );
    ensure!(
        schedule["target_pawn"].as_i64() == Some(entity_id.into()),
        "schedule target_pawn differs from CLI pawn"
    );
    let serial = u32::try_from(
        schedule["target_serial"]
            .as_u64()
            .context("target_serial")?,
    )?;
    let class_id = u32::try_from(schedule["class_id"].as_u64().context("class_id")?)?;
    let body_path = i32::try_from(schedule["body_path"].as_i64().context("body_path")?)?;
    let dynamic_field = i32::try_from(
        schedule["dynamic_field"]
            .as_i64()
            .context("dynamic_field")?,
    )?;
    let offset = i32::try_from(
        schedule["target_tick_offset"]
            .as_i64()
            .context("target_tick_offset")?,
    )?;
    ensure!(
        class_id == 41 && body_path == 12 && dynamic_field == 59,
        "slot-stream graft supports the grafted CCSPlayerPawn AG2 fields only"
    );
    let decode = |raw: &str| -> Result<Vec<u8>> {
        ensure!(raw.len() % 2 == 0, "odd-length hex");
        (0..raw.len())
            .step_by(2)
            .map(|at| Ok(u8::from_str_radix(&raw[at..at + 2], 16)?))
            .collect()
    };
    let mut tables = BTreeMap::new();
    for entry in schedule["slot_tables"].as_array().context("slot_tables")? {
        let tick = i32::try_from(entry["tick"].as_i64().context("slot table tick")?)?;
        let slots = entry["slots"]
            .as_array()
            .context("slot table slots")?
            .iter()
            .map(|value| decode(value.as_str().context("slot hex")?))
            .collect::<Result<Vec<_>>>()?;
        ensure!(
            !slots.is_empty() && slots.len() <= 64 && slots.iter().all(|s| !s.is_empty()),
            "slot table at tick {tick} is empty, oversized or has an empty topology"
        );
        ensure!(
            tables.insert(tick, slots).is_none(),
            "duplicate slot table tick {tick}"
        );
    }
    let mut dynamics = BTreeMap::new();
    let mut active = BTreeMap::new();
    let mut undecoded = 0usize;
    for frame in schedule["frames"].as_array().context("frames")? {
        let tick = i32::try_from(frame["target_tick"].as_i64().context("frame tick")?)?;
        let slot = u32::try_from(frame["active_slot"].as_u64().context("frame active_slot")?)?;
        let dynamic = decode(frame["dynamic_hex"].as_str().context("frame dynamic_hex")?)?;
        let table = tables
            .range(..=tick)
            .next_back()
            .map(|(_, t)| t)
            .with_context(|| format!("frame tick {tick} precedes the first slot table"))?;
        let topology = table.get(slot as usize).with_context(|| {
            format!(
                "tick {tick} active slot {slot} outside a {}-slot table",
                table.len()
            )
        })?;
        let sequence = demo_writer::poserecipe::topology(topology)
            .with_context(|| format!("invalid topology in active slot at tick {tick}"))?;
        ensure!(
            matches!(dynamic.len(), 32 | 64 | 96 | 128),
            "unsupported payload width at tick {tick}"
        );
        // Same-build engine payloads are copied verbatim; the local decoder does not cover
        // every sampler layout, so an undecodable frame is counted rather than rejected.
        if demo_writer::poserecipe::samplers(&sequence, &dynamic).is_none() {
            undecoded += 1;
        }
        ensure!(
            dynamics.insert(tick, dynamic).is_none(),
            "duplicate frame tick {tick}"
        );
        active.insert(tick, slot);
    }
    let (first, last) = (
        *dynamics.keys().next().context("no frames")?,
        *dynamics.keys().last().unwrap(),
    );
    // Frames may skip ticks where the target pawn has no entity update to carry them; the
    // client then holds the previous recipe, and a slot table change lands on the next frame.
    ensure!(
        tables.keys().next() == Some(&first),
        "first slot table must be at the first frame tick"
    );
    let first_table = tables.values().next().unwrap().clone();
    let seed = demo_writer::RestorePoseSeed {
        entity_id,
        class_id,
        serial: Some(serial),
        body_path,
        slots_field: 58,
        active_slot_field: 60,
        dynamic_field,
        version_field: 61,
        context_field: 63,
        topology: first_table[active[&first] as usize].clone(),
        dynamic: dynamics[&first].clone(),
        emit_shape: true,
        emit_topology: false,
        emit_version: false,
        emit_context: false,
        seed_on_create: true,
        recipe_version: 3,
        context_iteration: 2,
        dynamic_tick_offset: Some(offset),
        refresh_dynamic_on_update: true,
        refresh_window: Some((first, last)),
        donor_ticks_only: true,
        sampler_advance: None,
        donor_dynamic_by_tick: dynamics,
        donor_topologies: Vec::new(),
        donor_slot_by_tick: active,
        preserved_slot_topologies: Vec::new(),
        donor_slot_tables: tables,
        suppress_legacy_predicted: false,
    };
    let (output, seeds) = demo_writer::seed_restore_pose_fields(&demo, seed)?;
    let path = Path::new(&args[1]);
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .with_context(|| format!("create {}", path.display()))?;
    file.write_all(&output)?;
    println!("slot-stream grafted {seeds} pawn updates over ticks {first}..{last} ({undecoded} frames outside the local decoder); {} -> {} bytes",
             demo.len(), output.len());
    Ok(())
}

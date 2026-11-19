//! One whole-history body schedule, including existing checkpoint/create copies.
use anyhow::{bail, Context, Result};
use serde::Deserialize;
use std::io::Write;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Schedule { writes: Vec<Row> }
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    tick: i32, entity_index: i32, class_id: u32, serial: u32,
    field_path: Vec<i32>, angles: [f32; 3], max_abs_error: f32,
}
fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 3 {
        bail!("usage: schedule-body-timeline-v1 <demo> <schedule.json> <new-output>");
    }
    let source = std::fs::read(&args[0])?;
    let schedule: Schedule = serde_json::from_slice(&std::fs::read(&args[1])?)?;
    if schedule.writes.is_empty() || schedule.writes.len() > 131072 {
        bail!("bounded nonempty whole-history schedule required");
    }
    let writes = schedule.writes.into_iter().map(|r| demo_writer::ScheduledFieldWrite {
        tick: r.tick, entity_id: r.entity_index, class_id: r.class_id, serial: r.serial,
        field_path: r.field_path,
        value: demo_writer::ScheduledScalar::QAnglePres {
            angles: r.angles, max_abs_error: r.max_abs_error,
        },
    }).collect();
    // Existing creates are explicit opt-in. The library never synthesizes a
    // missing entity, guards class/serial/schema and counts each planned cell
    // once while repeating its write in existing checkpoint/create copies.
    let (patched, count) =
        demo_writer::replace_scheduled_entity_writes_with_create(&source, writes, true)?;
    let mut file = std::fs::OpenOptions::new().write(true).create_new(true).open(&args[2])
        .context("fresh output required")?;
    file.write_all(&patched)?;
    println!("applied {count} whole-history body cells; {} -> {} bytes", source.len(), patched.len());
    Ok(())
}

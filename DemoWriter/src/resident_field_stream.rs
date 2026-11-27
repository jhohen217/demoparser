//! Stream exact-generation resident queries through one ordered replay.
use crate::{boundary, frame, index, AuditedEntityField, EntityFieldAuditQuery};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{BufRead, Read, Write};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct QueryGroup {
    queries: Vec<EntityFieldAuditQuery>,
}

#[derive(Serialize)]
struct PacketField<'a> {
    #[serde(flatten)]
    field: &'a AuditedEntityField,
    frame_index: usize,
    packet_role: &'static str,
}

type Identity = (i32, u32, u32);

fn validate_query_group(queries: &[EntityFieldAuditQuery], previous: Option<i32>) -> Result<i32> {
    let tick = queries.first().context("empty resident query group")?.tick;
    ensure!(tick >= 0 && previous.is_none_or(|t| tick > t), "resident query ticks must increase");
    let mut identities = BTreeSet::new();
    for query in queries {
        ensure!(query.tick == tick, "mixed ticks in resident query group");
        ensure!((0..32768).contains(&query.entity_id) && query.serial < (1 << 17),
            "invalid resident query generation");
        ensure!(identities.insert(query.entity_id), "repeated entity in resident query group");
        let paths: BTreeSet<_> = query.field_paths.iter().collect();
        ensure!(paths.len() == query.field_paths.len() && paths.iter().all(|path|
            !path.is_empty() && path.len() <= 7 && path.iter().all(|&index| index >= 0)),
            "invalid or repeated resident query path");
    }
    Ok(tick)
}

fn read_group(input: &mut impl BufRead, previous: Option<i32>) -> Result<Option<QueryGroup>> {
    let mut line = Vec::new();
    let byte_limit = 4 * 1024 * 1024;
    if input.take(byte_limit + 1).read_until(b'\n', &mut line)? == 0 {
        return Ok(None);
    }
    ensure!(line.len() as u64 <= byte_limit, "resident query group exceeds 4 MiB");
    let group: QueryGroup = serde_json::from_slice(&line)?;
    validate_query_group(&group.queries, previous)?;
    Ok(Some(group))
}

/// One JSON object per input tick. Output uses the same field rows as the
/// legacy resident auditor, retaining each copy at a shared checkpoint label.
/// Both packet order and the network baseline history come from the original.
pub fn write_resident_field_stream(
    demo: &[u8],
    input: &mut impl BufRead,
    output: &mut impl Write,
) -> Result<()> {
    write_resident_field_stream_with_packet_roles(demo, input, output, false)
}

pub fn write_resident_field_stream_with_packet_roles(
    demo: &[u8],
    input: &mut impl BufRead,
    output: &mut impl Write,
    include_packet_roles: bool,
) -> Result<()> {
    let idx = index::DemoIndex::build(demo)?;
    let last_frame: BTreeMap<_, _> = idx.frames.iter().filter(|f|
        matches!(f.cmd, frame::CMD_PACKET | frame::CMD_SIGNON_PACKET | frame::CMD_FULL_PACKET))
        .map(|f| (f.tick(), f.index)).collect();
    let builder = boundary::BoundaryBuilder::new(demo, &idx)?;
    let mut editor = boundary::EntityEditor::new(&builder, boundary::EntityEdit::default());
    let mut tables = boundary::Tables::default();
    let mut decoder = snap::raw::Decoder::new();
    let mut dec_buf = Vec::new();
    let mut pending = Some(read_group(input, None)?.context("no resident queries")?);
    let mut seen = BTreeSet::<Identity>::new();
    for frame in &idx.frames {
        let Some(group) = &pending else { break };
        let tick = group.queries[0].tick;
        let final_frame = *last_frame.get(&tick)
            .with_context(|| format!("no entity frame at requested tick {tick}"))?;
        ensure!(frame.index <= final_frame, "resident query order differs from frame order");
        let matches_tick = frame.tick() == tick && matches!(frame.cmd,
            frame::CMD_PACKET | frame::CMD_SIGNON_PACKET | frame::CMD_FULL_PACKET);
        if matches_tick {
            editor.set_resident_audit_queries(group.queries.clone());
        }
        ensure!(crate::replay_restore_entity_frame(demo, frame, &mut editor, Some(&mut tables), &mut decoder, &mut dec_buf)?.is_none(),
            "read-only replay produced a replacement frame");
        for row in editor.stats.audited_entity_fields.drain(..) {
            seen.insert((row.entity_id, row.class_id, row.serial));
            if include_packet_roles {
                let packet_role = match frame.cmd {
                    frame::CMD_PACKET => "ordinary",
                    frame::CMD_FULL_PACKET => "checkpoint",
                    frame::CMD_SIGNON_PACKET => "signon",
                    _ => anyhow::bail!("resident field has no physical packet role"),
                };
                serde_json::to_writer(&mut *output, &PacketField {
                    field: &row, frame_index: frame.index, packet_role,
                })?;
            } else {
                serde_json::to_writer(&mut *output, &row)?;
            }
            output.write_all(b"\n")?;
        }
        if matches_tick {
            editor.set_resident_audit_queries(Vec::new());
        }
        if frame.index == final_frame {
            for q in &group.queries {
                ensure!(seen.contains(&(q.entity_id, q.class_id, q.serial)),
                    "missing resident generation {}:{} at tick {tick}", q.entity_id, q.serial);
            }
            seen.clear();
            pending = read_group(input, Some(tick))?;
        }
    }
    ensure!(pending.is_none(), "unconsumed resident query group");
    output.flush()?;
    Ok(())
}

/// Direct in-memory variant of [`write_resident_field_stream_with_packet_roles`]
/// that skips JSONL roundtrips and restricts entity value tracking to the queried IDs.
pub fn audit_resident_field_groups_with_packet_roles(
    demo: &[u8],
    groups: &[Vec<EntityFieldAuditQuery>],
) -> Result<Vec<(usize, &'static str, AuditedEntityField)>> {
    ensure!(!groups.is_empty(), "no resident queries");
    let mut previous = None;
    let mut watched_ids = BTreeSet::new();
    let max_tick = {
        let mut last_tick = 0i32;
        for queries in groups {
            let tick = validate_query_group(queries, previous)?;
            previous = Some(tick);
            last_tick = tick;
            for q in queries {
                watched_ids.insert(q.entity_id);
            }
        }
        last_tick
    };
    let idx = index::DemoIndex::build(demo)?;
    let last_frame: BTreeMap<_, _> = idx
        .frames
        .iter()
        .filter(|f| {
            matches!(
                f.cmd,
                frame::CMD_PACKET | frame::CMD_SIGNON_PACKET | frame::CMD_FULL_PACKET
            )
        })
        .map(|f| (f.tick(), f.index))
        .collect();
    let builder = boundary::BoundaryBuilder::new(demo, &idx)?;
    let mut editor = boundary::EntityEditor::new(&builder, boundary::EntityEdit::default());
    editor.set_watched_audit_ids(watched_ids);
    let mut tables = boundary::Tables::default();
    let mut decoder = snap::raw::Decoder::new();
    let mut dec_buf = Vec::new();
    let mut out = Vec::new();
    let mut seen = BTreeSet::<Identity>::new();
    let mut group_idx = 0usize;
    for frame in &idx.frames {
        let Some(queries) = groups.get(group_idx) else {
            break;
        };
        let tick = queries[0].tick;
        let final_frame = *last_frame
            .get(&tick)
            .with_context(|| format!("no entity frame at requested tick {tick}"))?;
        ensure!(
            frame.index <= final_frame,
            "resident query order differs from frame order"
        );
        if frame.tick() > max_tick {
            break;
        }
        let matches_tick = frame.tick() == tick
            && matches!(
                frame.cmd,
                frame::CMD_PACKET | frame::CMD_SIGNON_PACKET | frame::CMD_FULL_PACKET
            );
        if matches_tick {
            editor.set_resident_audit_queries(queries.clone());
        }
        ensure!(
            crate::replay_restore_entity_frame(
                demo,
                frame,
                &mut editor,
                Some(&mut tables),
                &mut decoder,
                &mut dec_buf
            )?
            .is_none(),
            "read-only replay produced a replacement frame"
        );
        for row in editor.stats.audited_entity_fields.drain(..) {
            seen.insert((row.entity_id, row.class_id, row.serial));
            let packet_role = match frame.cmd {
                frame::CMD_PACKET => "ordinary",
                frame::CMD_FULL_PACKET => "checkpoint",
                frame::CMD_SIGNON_PACKET => "signon",
                _ => anyhow::bail!("resident field has no physical packet role"),
            };
            out.push((frame.index, packet_role, row));
        }
        if matches_tick {
            editor.set_resident_audit_queries(Vec::new());
        }
        if frame.index == final_frame {
            for q in queries {
                ensure!(
                    seen.contains(&(q.entity_id, q.class_id, q.serial)),
                    "missing resident generation {}:{} at tick {tick}",
                    q.entity_id,
                    q.serial
                );
            }
            seen.clear();
            group_idx += 1;
        }
    }
    ensure!(group_idx == groups.len(), "unconsumed resident query group");
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn group(ticks: &[i32]) -> Cursor<Vec<u8>> {
        let queries: Vec<_> = ticks.iter().enumerate().map(|(i, tick)| serde_json::json!({
            "tick": tick,
            "entity_id": i + 1,
            "class_id": 44,
            "serial": 9,
            "field_paths": [[5], [6, 1]],
        })).collect();
        Cursor::new(serde_json::to_vec(&serde_json::json!({"queries": queries})).unwrap())
    }

    #[test]
    fn admits_tick_zero_and_later_unique_ticks() {
        assert_eq!(read_group(&mut group(&[0, 0]), None).unwrap().unwrap().queries.len(), 2);
        assert!(read_group(&mut group(&[3]), Some(0)).unwrap().is_some());
    }

    #[test]
    fn refuses_repeated_or_mixed_ticks_and_empty_groups() {
        assert!(read_group(&mut group(&[2]), Some(2)).is_err());
        assert!(read_group(&mut group(&[2, 3]), None).is_err());
        assert!(read_group(&mut group(&[]), None).is_err());
    }
}

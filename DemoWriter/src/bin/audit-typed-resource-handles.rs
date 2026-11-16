use anyhow::{bail, Context, Result};
use demo_writer::{
    audit_restore_entity_fields, inspect_restore_entity_events,
    inspect_restore_typed_resource_field_writes, EntityFieldAuditQuery,
    TypedResourceFieldWrite,
};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;

#[derive(Debug, Deserialize)]
struct WarningAudit {
    candidate_path_resource_ids: BTreeMap<String, String>,
}

#[derive(Debug, Deserialize)]
struct Event {
    tick: i32,
    entity: i32,
    class_id: u32,
    class_name: String,
    serial: u32,
    kind: String,
    checkpoint: bool,
}

#[derive(Debug, Clone, Serialize)]
struct MatchRow {
    record_kind: String,
    tick: i32,
    entity_id: i32,
    class_id: u32,
    class_name: String,
    serial: u32,
    field_path: Vec<i32>,
    field_name: String,
    schema_type: String,
    resource_id: String,
    warning_paths: Vec<String>,
    checkpoint_create_at_tick: bool,
    value: String,
}

#[derive(Debug, Serialize)]
struct Output {
    schema: &'static str,
    source_demo: String,
    source_demo_sha256: String,
    candidate_ids_sha256: String,
    exporter_sha256: String,
    candidate_resource_paths: usize,
    typed_packet_writes: usize,
    exact_create_snapshot_queries: usize,
    exact_create_snapshot_fields: usize,
    typed_write_types: BTreeMap<String, usize>,
    typed_write_fields: BTreeMap<String, usize>,
    create_snapshot_types: BTreeMap<String, usize>,
    matches: Vec<MatchRow>,
    summary: BTreeMap<String, usize>,
    caveats: Vec<&'static str>,
}

fn is_resource_type(schema_type: &str) -> bool {
    let outer = schema_type
        .trim()
        .split(['<', '[', '*', ' '])
        .next()
        .unwrap_or("");
    outer == "CStrongHandle" || outer == "ResourceId_t"
}

fn parse_handle(value: &str) -> Option<u64> {
    value
        .trim()
        .strip_prefix("U64(")?
        .strip_suffix(')')?
        .parse()
        .ok()
}

fn id_from_hex(value: &str) -> Result<u64> {
    let raw = value.strip_prefix("0x").context("resource ID lacks 0x prefix")?;
    u64::from_str_radix(raw, 16).context("invalid resource ID")
}

fn sha256_hex(bytes: &[u8]) -> String {
    Sha256::digest(bytes).iter().map(|byte| format!("{byte:02X}")).collect()
}

fn exact_create_for(
    events: &[Event], entity: i32, class_id: u32, serial: u32, tick: i32, record_kind: &str,
) -> Option<bool> {
    let mut born = false;
    for event in events.iter().filter(|event| {
        event.entity == entity && event.class_id == class_id && event.serial == serial
    }) {
        if event.tick > tick { continue; }
        match event.kind.as_str() {
            "create" => born = true,
            // Effective snapshots are emitted only after the complete entity
            // message, so a same-tick delete makes the entity nonresident.
            // Packet writes carry the resident class/serial at decode time; a
            // later same-tick delete cannot invalidate that earlier write.
            "delete" if event.tick < tick
                || (record_kind == "effective_create_snapshot" && event.tick == tick) => born = false,
            _ => {}
        }
    }
    born.then(|| events.iter().any(|event| {
        event.entity == entity && event.class_id == class_id && event.serial == serial
            && event.tick == tick && event.kind == "create" && event.checkpoint
    }))
}

fn push_match(
    out: &mut Vec<MatchRow>,
    ids_to_paths: &BTreeMap<u64, Vec<String>>,
    events: &[Event],
    record_kind: &str,
    tick: i32,
    entity_id: i32,
    class_id: u32,
    serial: u32,
    field_path: Vec<i32>,
    field_name: String,
    schema_type: String,
    value: String,
) {
    if !is_resource_type(&schema_type) {
        return;
    }
    let Some(handle) = parse_handle(&value) else { return };
    let Some(warning_paths) = ids_to_paths.get(&handle) else { return };
    let Some(checkpoint_create_seen) = exact_create_for(
        events, entity_id, class_id, serial, tick, record_kind,
    ) else {
        return;
    };
    let class_name = events
        .iter()
        .find(|event| event.entity == entity_id && event.class_id == class_id && event.serial == serial)
        .map(|event| event.class_name.clone())
        .unwrap_or_default();
    out.push(MatchRow {
        record_kind: record_kind.to_owned(),
        tick,
        entity_id,
        class_id,
        class_name,
        serial,
        field_path,
        field_name,
        schema_type,
        resource_id: format!("0x{handle:016X}"),
        warning_paths: warning_paths.clone(),
        checkpoint_create_at_tick: checkpoint_create_seen,
        value,
    });
}

fn run(demo_path: PathBuf, warning_path: PathBuf, output_path: PathBuf) -> Result<()> {
    let demo = std::fs::read(&demo_path).with_context(|| format!("read {}", demo_path.display()))?;
    let warning_bytes = std::fs::read(&warning_path)?;
    let audit: WarningAudit = serde_json::from_slice(&warning_bytes)?;
    let exporter_bytes = std::fs::read(std::env::current_exe()?)?;
    let mut ids_to_paths = BTreeMap::<u64, Vec<String>>::new();
    for (path, id) in audit.candidate_path_resource_ids {
        ids_to_paths.entry(id_from_hex(&id)?).or_default().push(path);
    }
    let event_text = inspect_restore_entity_events(&demo)?;
    let events: Vec<Event> = serde_json::from_str(&event_text)?;
    let writes: Vec<TypedResourceFieldWrite> = inspect_restore_typed_resource_field_writes(&demo)?;

    let mut query_keys = BTreeSet::new();
    for event in &events {
        if event.kind == "create" {
            query_keys.insert((event.tick, event.entity, event.class_id, event.serial));
        }
    }
    let queries = query_keys
        .iter()
        .map(|(tick, entity_id, class_id, serial)| EntityFieldAuditQuery {
            tick: *tick,
            entity_id: *entity_id,
            class_id: *class_id,
            serial: *serial,
            field_paths: Vec::new(),
        })
        .collect::<Vec<_>>();
    let query_count = queries.len();
    let snapshots = audit_restore_entity_fields(&demo, queries)?;

    let mut matches = Vec::new();
    for write in &writes {
        push_match(
            &mut matches,
            &ids_to_paths,
            &events,
            "packet_write",
            write.tick,
            write.entity_id,
            write.class_id,
            write.serial,
            write.field_path.clone(),
            write.field_name.clone(),
            write.schema_type.clone(),
            write.value.clone(),
        );
    }
    for row in &snapshots {
        let Some(schema_type) = row.schema_type.clone() else { continue };
        push_match(
            &mut matches,
            &ids_to_paths,
            &events,
            "effective_create_snapshot",
            row.tick,
            row.entity_id,
            row.class_id,
            row.serial,
            row.field_path.clone(),
            row.field_name.clone(),
            schema_type,
            row.value.clone(),
        );
    }
    matches.sort_by(|a, b| {
        (&a.record_kind, a.tick, a.entity_id, a.serial, &a.field_path)
            .cmp(&(&b.record_kind, b.tick, b.entity_id, b.serial, &b.field_path))
    });
    matches.dedup_by(|a, b| {
        a.record_kind == b.record_kind && a.tick == b.tick && a.entity_id == b.entity_id
            && a.class_id == b.class_id && a.serial == b.serial && a.field_path == b.field_path
            && a.resource_id == b.resource_id
    });

    let mut summary = BTreeMap::<String, usize>::new();
    for row in &matches {
        *summary.entry(row.record_kind.clone()).or_default() += 1;
    }
    let mut typed_write_types = BTreeMap::<String, usize>::new();
    let mut typed_write_fields = BTreeMap::<String, usize>::new();
    let mut create_snapshot_types = BTreeMap::<String, usize>::new();
    for row in &writes {
        *typed_write_types.entry(row.schema_type.clone()).or_default() += 1;
        *typed_write_fields.entry(row.field_name.clone()).or_default() += 1;
    }
    for row in &snapshots {
        if let Some(schema_type) = row.schema_type.as_ref().filter(|t| is_resource_type(t)) {
            *create_snapshot_types.entry(schema_type.clone()).or_default() += 1;
        }
    }
    let output = Output {
        schema: "typed-resource-lifetime-audit.v1",
        source_demo: demo_path.display().to_string(),
        source_demo_sha256: sha256_hex(&demo),
        candidate_ids_sha256: sha256_hex(&warning_bytes),
        exporter_sha256: sha256_hex(&exporter_bytes),
        candidate_resource_paths: ids_to_paths.values().map(Vec::len).sum(),
        typed_packet_writes: writes.len(),
        exact_create_snapshot_queries: query_count,
        exact_create_snapshot_fields: snapshots.len(),
        typed_write_types,
        typed_write_fields,
        create_snapshot_types,
        matches,
        summary,
        caveats: vec![
            "Resource type is taken from the flattened serializer source type, never from U64 width or decoder.",
            "Packet rows carry exact entity/class/serial from the resident parser state.",
            "Effective rows are exact class/serial resident snapshots at create/checkpoint ticks; all fields inherited from the instance baseline are included.",
            "A match proves an entity-backed typed handle value in this demo; a miss does not classify the warning as unused.",
            "Particle and source_ts warnings may require non-entity event/resource binding and are not proven unused by this entity-field query.",
        ],
    };
    let encoded = serde_json::to_vec_pretty(&output)?;
    std::fs::write(&output_path, encoded).with_context(|| format!("write {}", output_path.display()))?;
    println!(
        "typed writes {}; create-snapshot fields {}; candidate matches {}; output {}",
        output.typed_packet_writes,
        output.exact_create_snapshot_fields,
        output.matches.len(),
        output_path.display()
    );
    Ok(())
}

fn main() -> Result<()> {
    let mut args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.len() != 3 {
        bail!("usage: audit-typed-resource-handles <demo> <resource-reference-audit.json> <output.json>");
    }
    run(args.remove(0).into(), args.remove(0).into(), args.remove(0).into())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn event(tick: i32, serial: u32, kind: &str, checkpoint: bool) -> Event {
        Event {
            tick, entity: 9, class_id: 5, class_name: "CTest".into(), serial,
            kind: kind.into(), checkpoint,
        }
    }

    #[test]
    fn ordinary_u64_fields_are_not_resource_handles() {
        assert!(!is_resource_type("uint64"));
        assert!(!is_resource_type("uint64[4]"));
        assert!(is_resource_type("CStrongHandle< InfoForResourceTypeCModel >"));
        assert!(is_resource_type("ResourceId_t"));
    }

    #[test]
    fn delete_and_index_reuse_reject_stale_identity() {
        let events = vec![
            event(2, 41, "create", false),
            event(8, 41, "delete", false),
            event(9, 42, "create", false),
        ];
        assert!(exact_create_for(&events, 9, 5, 41, 7, "packet_write").is_some());
        assert!(exact_create_for(&events, 9, 5, 41, 8, "packet_write").is_some());
        assert!(exact_create_for(&events, 9, 5, 41, 8, "effective_create_snapshot").is_none());
        assert!(exact_create_for(&events, 9, 5, 41, 10, "packet_write").is_none());
        assert!(exact_create_for(&events, 9, 5, 42, 10, "packet_write").is_some());
    }

    #[test]
    fn baseline_value_in_effective_create_snapshot_is_joined_and_defaults_are_ignored() {
        let events = vec![event(12, 77, "create", true)];
        let mut ids = BTreeMap::new();
        ids.insert(0x1234, vec!["models/test.vmdl_c".to_owned()]);
        let mut output = Vec::new();
        push_match(&mut output, &ids, &events, "effective_create_snapshot", 12,
            9, 5, 77, vec![3, 11], "m_hModel".into(),
            "CStrongHandle< InfoForResourceTypeCModel >".into(), "U64(4660)".into());
        push_match(&mut output, &ids, &events, "effective_create_snapshot", 12,
            9, 5, 77, vec![3, 11], "m_hModel".into(),
            "CStrongHandle< InfoForResourceTypeCModel >".into(), "<absent/default>".into());
        assert_eq!(output.len(), 1);
        assert!(output[0].checkpoint_create_at_tick);
        assert_eq!(output[0].warning_paths, vec!["models/test.vmdl_c"]);
    }
}

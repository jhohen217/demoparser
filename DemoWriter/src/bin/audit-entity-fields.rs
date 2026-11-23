//! Read-only exact-lifetime export of resident network fields, including class-baseline values.
use anyhow::{bail, ensure, Context, Result};
use demo_writer::EntityFieldAuditQuery;
use serde::Deserialize;

#[derive(Deserialize)]
struct QueryFile {
    queries: Vec<EntityFieldAuditQuery>,
}

fn simulation_ticks(value: &str) -> Result<Option<u32>> {
    if value == "<absent/default>" {
        return Ok(None);
    }
    let seconds: f32 = value
        .strip_prefix("F32(")
        .and_then(|s| s.strip_suffix(')'))
        .context("expected decoded simulation time")?
        .parse()?;
    // Match the legacy parser's float conversion and require a unique
    // inverse before exposing the serialized integer.
    let scale = 1.0_f32 / 30.0;
    let estimate = (f64::from(seconds) / f64::from(scale)).round();
    ensure!(
        (0.0..=f64::from(u32::MAX)).contains(&estimate),
        "simulation time is outside the serialized tick range"
    );
    let tick = estimate as u32;
    let matches = |n: u32| (n as f32 * scale).to_bits() == seconds.to_bits();
    ensure!(
        matches(tick)
            && !tick.checked_sub(1).is_some_and(matches)
            && !tick.checked_add(1).is_some_and(matches),
        "simulation time has no unique serialized tick"
    );
    Ok(Some(tick))
}

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let (demo_path, query_path, raw_simulation) = match args.as_slice() {
        [demo, queries] => (demo, queries, false),
        [flag, demo, queries] if flag == "--simulation-ticks" => (demo, queries, true),
        _ => bail!("usage: audit-entity-fields [--simulation-ticks] <demo> <queries.json>"),
    };
    let demo = std::fs::read(demo_path).with_context(|| format!("read demo {demo_path}"))?;
    let queries: QueryFile = serde_json::from_slice(
        &std::fs::read(query_path).with_context(|| format!("read query file {query_path}"))?,
    )?;
    let mut rows = demo_writer::audit_restore_entity_fields(&demo, queries.queries)?;
    if raw_simulation {
        for row in &mut rows {
            if row.field_name.ends_with(".m_flSimulationTime")
                && row.schema_type.as_deref() == Some("float32")
            {
                if let Some(tick) = simulation_ticks(&row.value)? {
                    row.value = format!("TimeTicks({tick})");
                }
            }
        }
    }
    println!("{}", serde_json::to_string_pretty(&rows)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_simulation_ticks_roundtrip_current_demo_range() {
        for tick in [0, 1, 66914, 142756, 188322] {
            let seconds = tick as f32 * (1.0_f32 / 30.0);
            assert_eq!(
                simulation_ticks(&format!("F32({seconds:?})")).unwrap(),
                Some(tick)
            );
        }
        assert_eq!(simulation_ticks("<absent/default>").unwrap(), None);
    }

    #[test]
    fn refuses_noncanonical_or_ambiguous_simulation_time() {
        assert!(simulation_ticks("F32(0.01)").is_err());
        assert!(simulation_ticks("F32(NaN)").is_err());
        let seconds = 50_000_000_f32 * (1.0_f32 / 30.0);
        assert!(simulation_ticks(&format!("F32({seconds:?})")).is_err());
    }
}

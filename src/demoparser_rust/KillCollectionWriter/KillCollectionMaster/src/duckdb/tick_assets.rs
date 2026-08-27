//! Reading and writing `tick_assets` rows.

use duckdb::{params, Connection, Result as DuckResult, Row};
use interface::models::tick_asset::{AssetStatus, TickAsset};
use std::collections::HashMap;

/// Identity of an asset row: the table's primary key.
type AssetKey = (String, i64, String);

/// The stored content of an asset row, excluding `written_at`.
///
/// Every payload column is compared, not just the path/size/checksum trio that identifies the
/// file. Skipping on a subset would leave a row whose file is unchanged but whose recorded
/// authority or lifetime counts are stale, which is a worse failure than an extra write.
#[derive(PartialEq)]
struct AssetPayload {
    collection_type: String,
    folder: String,
    format_version: i64,
    path: String,
    size_bytes: i64,
    checksum: String,
    status: String,
    grenade_traj: i64,
    authority_bytes: i64,
    agent_life_count: i64,
    weapon_lifetime_count: i64,
    inventory_delta_count: i64,
    world_weapon_delta_count: i64,
    checkpoint_tick: Option<i64>,
    logical_start_tick: Option<i64>,
    logical_end_tick: Option<i64>,
    source_path: Option<String>,
    source_bytes: Option<i64>,
}

impl AssetPayload {
    fn of(asset: &TickAsset) -> Self {
        Self {
            collection_type: asset.collection_type.clone(),
            folder: asset.folder.clone(),
            format_version: asset.format_version as i64,
            path: asset.path.clone(),
            size_bytes: asset.size_bytes,
            checksum: asset.checksum.clone(),
            status: asset.status.as_str().to_string(),
            grenade_traj: asset.grenade_traj as i64,
            authority_bytes: asset.authority_bytes,
            agent_life_count: asset.agent_life_count as i64,
            weapon_lifetime_count: asset.weapon_lifetime_count as i64,
            inventory_delta_count: asset.inventory_delta_count as i64,
            world_weapon_delta_count: asset.world_weapon_delta_count as i64,
            checkpoint_tick: asset.checkpoint_tick.map(i64::from),
            logical_start_tick: asset.logical_start_tick.map(i64::from),
            logical_end_tick: asset.logical_end_tick.map(i64::from),
            source_path: asset.source_path.clone(),
            source_bytes: asset.source_bytes,
        }
    }
}

fn key_of(asset: &TickAsset) -> AssetKey {
    (
        interface::utils::parser_utils::canonical_demo_name(&asset.demo_name),
        asset.collection_num as i64,
        asset.format.as_str().to_string(),
    )
}

/// Upsert asset rows. Re-running a collection replaces its rows rather than duplicating
/// them, so the table always reflects the most recent write attempt per format.
///
/// Rows whose stored content already matches are left untouched. `written_at` therefore means
/// "when this asset last changed" rather than "when an import last ran", which is what makes
/// it usable for finding the assets a run actually produced.
///
/// The writes share one transaction and one prepared statement. Previously each asset was its
/// own autocommitted statement, so a group of assets paid a commit per row.
pub fn record_tick_assets(conn: &Connection, assets: &[TickAsset]) -> DuckResult<()> {
    if assets.is_empty() {
        return Ok(());
    }

    let stored = load_payloads(conn, assets)?;
    let changed: Vec<&TickAsset> = assets
        .iter()
        .filter(|asset| stored.get(&key_of(asset)) != Some(&AssetPayload::of(asset)))
        .collect();

    if changed.is_empty() {
        return Ok(());
    }

    conn.execute("BEGIN TRANSACTION", [])?;
    match upsert_all(conn, &changed) {
        Ok(()) => {
            conn.execute("COMMIT", [])?;
            Ok(())
        }
        Err(e) => {
            // A partially applied asset group would claim files that may not exist. Report the
            // failure with nothing written rather than with some rows in place.
            let _ = conn.execute("ROLLBACK", []);
            Err(e)
        }
    }
}

/// Upsert changed asset rows inside a transaction owned by the caller. This is used when source
/// provenance and asset registration must share one commit.
pub fn record_tick_assets_in_transaction(
    conn: &Connection,
    assets: &[TickAsset],
) -> DuckResult<()> {
    if assets.is_empty() {
        return Ok(());
    }
    let stored = load_payloads(conn, assets)?;
    let changed = assets
        .iter()
        .filter(|asset| stored.get(&key_of(asset)) != Some(&AssetPayload::of(asset)))
        .collect::<Vec<_>>();
    upsert_all(conn, &changed)
}

/// Bulk upsert for catalogue repair, whose caller has already selected only missing/stale rows.
/// Staging avoids paying one primary-key conflict operation per asset, which becomes hours of
/// CPU time on folder-scale legacy repairs.
pub fn repair_tick_assets_in_transaction(
    conn: &Connection,
    assets: &[TickAsset],
) -> DuckResult<()> {
    if assets.is_empty() {
        return Ok(());
    }
    conn.execute(
        "CREATE TEMP TABLE repair_tick_assets AS SELECT * FROM tick_assets WHERE 1 = 0",
        [],
    )?;
    const CHUNK_SIZE: usize = 200;
    for chunk in assets.chunks(CHUNK_SIZE) {
        let values = chunk
            .iter()
            .map(|_| format!("({})", (0..21).map(|_| "?").collect::<Vec<_>>().join(", ")))
            .collect::<Vec<_>>()
            .join(", ");
        let mut params: Vec<Box<dyn duckdb::ToSql>> = Vec::with_capacity(chunk.len() * 21);
        for asset in chunk {
            params.push(Box::new(interface::utils::parser_utils::canonical_demo_name(
                &asset.demo_name,
            )));
            params.push(Box::new(asset.collection_num as i64));
            params.push(Box::new(asset.collection_type.clone()));
            params.push(Box::new(asset.folder.clone()));
            params.push(Box::new(asset.format.as_str().to_string()));
            params.push(Box::new(asset.format_version as i64));
            params.push(Box::new(asset.path.clone()));
            params.push(Box::new(asset.size_bytes));
            params.push(Box::new(asset.checksum.clone()));
            params.push(Box::new(asset.status.as_str().to_string()));
            params.push(Box::new(asset.grenade_traj as i64));
            params.push(Box::new(asset.authority_bytes));
            params.push(Box::new(asset.agent_life_count as i64));
            params.push(Box::new(asset.weapon_lifetime_count as i64));
            params.push(Box::new(asset.inventory_delta_count as i64));
            params.push(Box::new(asset.world_weapon_delta_count as i64));
            params.push(Box::new(asset.checkpoint_tick.map(i64::from)));
            params.push(Box::new(asset.logical_start_tick.map(i64::from)));
            params.push(Box::new(asset.logical_end_tick.map(i64::from)));
            params.push(Box::new(asset.source_path.clone()));
            params.push(Box::new(asset.source_bytes));
        }
        let refs = params
            .iter()
            .map(|value| value.as_ref() as &dyn duckdb::ToSql)
            .collect::<Vec<_>>();
        conn.execute(
            &format!(
                "INSERT INTO repair_tick_assets (
                    demo_name, collection_num, collection_type, folder, format, format_version,
                    path, size_bytes, checksum, status, grenade_traj, authority_bytes,
                    agent_life_count, weapon_lifetime_count, inventory_delta_count,
                    world_weapon_delta_count, checkpoint_tick, logical_start_tick,
                    logical_end_tick, source_path, source_bytes
                 ) VALUES {values}"
            ),
            refs.as_slice(),
        )?;
    }
    conn.execute("UPDATE repair_tick_assets SET written_at = CURRENT_TIMESTAMP", [])?;
    conn.execute(
        "INSERT INTO tick_assets SELECT * FROM repair_tick_assets
         ON CONFLICT (demo_name, collection_num, format) DO UPDATE SET
            collection_type = excluded.collection_type,
            folder = excluded.folder,
            format_version = excluded.format_version,
            path = excluded.path,
            size_bytes = excluded.size_bytes,
            checksum = excluded.checksum,
            status = excluded.status,
            grenade_traj = excluded.grenade_traj,
            authority_bytes = excluded.authority_bytes,
            agent_life_count = excluded.agent_life_count,
            weapon_lifetime_count = excluded.weapon_lifetime_count,
            inventory_delta_count = excluded.inventory_delta_count,
            world_weapon_delta_count = excluded.world_weapon_delta_count,
            checkpoint_tick = excluded.checkpoint_tick,
            logical_start_tick = excluded.logical_start_tick,
            logical_end_tick = excluded.logical_end_tick,
            source_path = excluded.source_path,
            source_bytes = excluded.source_bytes,
            written_at = excluded.written_at",
        [],
    )?;
    conn.execute("DROP TABLE repair_tick_assets", [])?;
    Ok(())
}

fn upsert_all(conn: &Connection, assets: &[&TickAsset]) -> DuckResult<()> {
    let mut stmt = conn.prepare(
        "INSERT INTO tick_assets (
            demo_name, collection_num, collection_type, folder,
            format, format_version, path, size_bytes, checksum,
            status, grenade_traj, authority_bytes, agent_life_count,
            weapon_lifetime_count, inventory_delta_count, world_weapon_delta_count,
            checkpoint_tick, logical_start_tick, logical_end_tick, source_path, source_bytes,
            written_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT (demo_name, collection_num, format) DO UPDATE SET
            collection_type = excluded.collection_type,
            folder          = excluded.folder,
            format_version  = excluded.format_version,
            path            = excluded.path,
            size_bytes      = excluded.size_bytes,
            checksum        = excluded.checksum,
            status          = excluded.status,
            grenade_traj    = excluded.grenade_traj,
            authority_bytes = excluded.authority_bytes,
            agent_life_count = excluded.agent_life_count,
            weapon_lifetime_count = excluded.weapon_lifetime_count,
            inventory_delta_count = excluded.inventory_delta_count,
            world_weapon_delta_count = excluded.world_weapon_delta_count,
            checkpoint_tick = excluded.checkpoint_tick,
            logical_start_tick = excluded.logical_start_tick,
            logical_end_tick = excluded.logical_end_tick,
            source_path = excluded.source_path,
            source_bytes = excluded.source_bytes,
            written_at      = excluded.written_at",
    )?;

    for asset in assets {
        let demo_name = interface::utils::parser_utils::canonical_demo_name(&asset.demo_name);
        stmt.execute(params![
            &demo_name,
            asset.collection_num as i64,
            &asset.collection_type,
            &asset.folder,
            asset.format.as_str(),
            asset.format_version as i64,
            &asset.path,
            asset.size_bytes,
            &asset.checksum,
            asset.status.as_str(),
            asset.grenade_traj as i64,
            asset.authority_bytes,
            asset.agent_life_count as i64,
            asset.weapon_lifetime_count as i64,
            asset.inventory_delta_count as i64,
            asset.world_weapon_delta_count as i64,
            asset.checkpoint_tick.map(i64::from),
            asset.logical_start_tick.map(i64::from),
            asset.logical_end_tick.map(i64::from),
            &asset.source_path,
            asset.source_bytes,
        ])?;
    }

    Ok(())
}

/// The rows already stored for the demos this batch touches.
///
/// One prepared lookup per distinct demo rather than a scan of the whole table: the primary key
/// leads with `demo_name`, and a batch touches few demos relative to everything accumulated.
fn load_payloads(
    conn: &Connection,
    assets: &[TickAsset],
) -> DuckResult<HashMap<AssetKey, AssetPayload>> {
    let mut demos: Vec<String> = assets
        .iter()
        .map(|asset| interface::utils::parser_utils::canonical_demo_name(&asset.demo_name))
        .collect();
    demos.sort_unstable();
    demos.dedup();

    let mut stmt = conn.prepare(
        "SELECT collection_num, format, collection_type, folder, format_version, path,
                size_bytes, checksum, status, grenade_traj, authority_bytes,
                agent_life_count, weapon_lifetime_count, inventory_delta_count,
                world_weapon_delta_count, checkpoint_tick, logical_start_tick,
                logical_end_tick, source_path, source_bytes
         FROM tick_assets WHERE demo_name = ?",
    )?;

    let mut stored = HashMap::new();
    for demo in demos {
        let rows = stmt.query_map(params![&demo], |row| {
            Ok((
                int(row, 0)?,
                text(row, 1)?,
                AssetPayload {
                    collection_type: text(row, 2)?,
                    folder: text(row, 3)?,
                    format_version: int(row, 4)?,
                    path: text(row, 5)?,
                    size_bytes: int(row, 6)?,
                    checksum: text(row, 7)?,
                    status: text(row, 8)?,
                    grenade_traj: int(row, 9)?,
                    authority_bytes: int(row, 10)?,
                    agent_life_count: int(row, 11)?,
                    weapon_lifetime_count: int(row, 12)?,
                    inventory_delta_count: int(row, 13)?,
                    world_weapon_delta_count: int(row, 14)?,
                    checkpoint_tick: optional_int(row, 15)?,
                    logical_start_tick: optional_int(row, 16)?,
                    logical_end_tick: optional_int(row, 17)?,
                    source_path: optional_text(row, 18)?,
                    source_bytes: optional_int(row, 19)?,
                },
            ))
        })?;

        for row in rows {
            let (collection_num, format, payload) = row?;
            stored.insert((demo.to_string(), collection_num, format), payload);
        }
    }

    Ok(stored)
}

/// Every payload column but the key is nullable, and rows written before a column existed hold
/// NULL. Reading those as a default makes them compare unequal to any real payload, so such a
/// row is rewritten rather than mistaken for up to date.
fn text(row: &Row, index: usize) -> DuckResult<String> {
    Ok(row.get::<_, Option<String>>(index)?.unwrap_or_default())
}

fn int(row: &Row, index: usize) -> DuckResult<i64> {
    Ok(row.get::<_, Option<i64>>(index)?.unwrap_or_default())
}

fn optional_text(row: &Row, index: usize) -> DuckResult<Option<String>> {
    row.get(index)
}

fn optional_int(row: &Row, index: usize) -> DuckResult<Option<i64>> {
    row.get(index)
}

/// Count assets by status for a format, for reporting and for reconciling the database
/// against what is actually on disk.
pub fn count_by_status(conn: &Connection, format: &str, status: AssetStatus) -> DuckResult<i64> {
    conn.query_row(
        "SELECT COUNT(*) FROM tick_assets WHERE format = ? AND status = ?",
        params![format, status.as_str()],
        |row| row.get(0),
    )
}

/// Assets whose recorded file is missing or no longer matches the recorded size.
///
/// This is the query the pipeline could not previously answer: which collections claim to
/// have tick data that is not actually on disk.
pub fn find_missing_or_changed(conn: &Connection) -> DuckResult<Vec<(String, i32, String)>> {
    let mut stmt = conn.prepare(
        "SELECT demo_name, collection_num, format, path, size_bytes
         FROM tick_assets WHERE status = 'complete'",
    )?;
    let rows = stmt.query_map([], |row| {
        Ok((
            row.get::<_, String>(0)?,
            row.get::<_, i64>(1)? as i32,
            row.get::<_, String>(2)?,
            row.get::<_, String>(3)?,
            row.get::<_, i64>(4)?,
        ))
    })?;

    let mut stale = Vec::new();
    for row in rows {
        let (demo, num, format, path, size) = row?;
        let on_disk = std::fs::metadata(&path).ok().map(|m| m.len() as i64);
        if on_disk != Some(size) {
            stale.push((demo, num, format));
        }
    }
    Ok(stale)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::duckdb::schema::initialize_tables;
    use interface::models::tick_asset::AssetFormat;

    fn db() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        initialize_tables(&conn).unwrap();
        conn
    }

    fn asset(format: AssetFormat, num: i32, path: &str, size: i64) -> TickAsset {
        TickAsset {
            demo_name: "demo1".to_string(),
            collection_num: num,
            collection_type: "ACE".to_string(),
            folder: "test".to_string(),
            format,
            format_version: 5,
            path: path.to_string(),
            size_bytes: size,
            checksum: "0123456789abcdef".to_string(),
            status: AssetStatus::Complete,
            grenade_traj: 1,
            authority_bytes: 0,
            agent_life_count: 0,
            weapon_lifetime_count: 0,
            inventory_delta_count: 0,
            world_weapon_delta_count: 0,
            checkpoint_tick: None,
            logical_start_tick: None,
            logical_end_tick: None,
            source_path: None,
            source_bytes: None,
        }
    }

    #[test]
    fn both_formats_for_one_collection_coexist() {
        let conn = db();
        record_tick_assets(
            &conn,
            &[
                asset(AssetFormat::Npz, 1, "a.npz", 100),
                asset(AssetFormat::S2r, 1, "a.s2r", 50),
            ],
        )
        .unwrap();

        let total: i64 = conn
            .query_row("SELECT COUNT(*) FROM tick_assets", [], |r| r.get(0))
            .unwrap();
        assert_eq!(total, 2, "NPZ and S2R are separate assets");
        assert_eq!(
            count_by_status(&conn, "NPZ", AssetStatus::Complete).unwrap(),
            1
        );
        assert_eq!(
            count_by_status(&conn, "S2R", AssetStatus::Complete).unwrap(),
            1
        );
    }

    #[test]
    fn rewriting_a_collection_replaces_rather_than_duplicates() {
        let conn = db();
        let mut first = asset(AssetFormat::S2r, 1, "a.s2r", 50);
        first.demo_name = "demo1.dem.gz".into();
        record_tick_assets(&conn, &[first]).unwrap();

        let mut updated = asset(AssetFormat::S2r, 1, "a.s2r", 999);
        updated.demo_name = "demo1.dem.zst".into();
        updated.checksum = "ffffffffffffffff".to_string();
        record_tick_assets(&conn, &[updated]).unwrap();

        let (count, size): (i64, i64) = conn
            .query_row(
                "SELECT COUNT(*), MAX(size_bytes) FROM tick_assets",
                [],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .unwrap();
        assert_eq!(count, 1);
        assert_eq!(size, 999, "the newer write must win");
    }

    /// Two players can each produce a collection in the same round; keying on
    /// collection_num keeps them distinct.
    #[test]
    fn collections_from_the_same_round_do_not_collide() {
        let conn = db();
        record_tick_assets(
            &conn,
            &[
                asset(AssetFormat::S2r, 1, "a.s2r", 10),
                asset(AssetFormat::S2r, 2, "b.s2r", 20),
            ],
        )
        .unwrap();

        let total: i64 = conn
            .query_row("SELECT COUNT(*) FROM tick_assets", [], |r| r.get(0))
            .unwrap();
        assert_eq!(total, 2);
    }

    #[test]
    fn a_failed_asset_is_not_counted_complete() {
        let conn = db();
        let mut failed = asset(AssetFormat::Npz, 1, "a.npz", 0);
        failed.status = AssetStatus::Failed;
        record_tick_assets(&conn, &[failed]).unwrap();

        assert_eq!(
            count_by_status(&conn, "NPZ", AssetStatus::Complete).unwrap(),
            0
        );
        assert_eq!(
            count_by_status(&conn, "NPZ", AssetStatus::Failed).unwrap(),
            1
        );
    }

    /// `written_at` is stamped from a sentinel so the assertion does not depend on clock
    /// resolution between two writes in the same test.
    fn stamp(conn: &Connection, sentinel: &str) {
        conn.execute(
            "UPDATE tick_assets SET written_at = ?::TIMESTAMP",
            params![sentinel],
        )
        .unwrap();
    }

    fn written_at(conn: &Connection) -> String {
        conn.query_row(
            "SELECT COALESCE(CAST(written_at AS TEXT), '') FROM tick_assets",
            [],
            |row| row.get(0),
        )
        .unwrap()
    }

    #[test]
    fn an_unchanged_asset_is_not_rewritten() {
        let conn = db();
        record_tick_assets(&conn, &[asset(AssetFormat::S2r, 1, "a.s2r", 50)]).unwrap();
        stamp(&conn, "2001-01-01 00:00:00");

        record_tick_assets(&conn, &[asset(AssetFormat::S2r, 1, "a.s2r", 50)]).unwrap();

        assert!(
            written_at(&conn).starts_with("2001-01-01"),
            "an identical asset must leave written_at alone, or the column cannot say which \
             assets an import actually touched"
        );
    }

    #[test]
    fn a_changed_count_alone_still_rewrites() {
        let conn = db();
        record_tick_assets(&conn, &[asset(AssetFormat::S2r, 1, "a.s2r", 50)]).unwrap();
        stamp(&conn, "2001-01-01 00:00:00");

        // The file is byte-identical; only a recorded count moved. Suppressing this would
        // leave the row describing the asset incorrectly.
        let mut recounted = asset(AssetFormat::S2r, 1, "a.s2r", 50);
        recounted.agent_life_count = 7;
        record_tick_assets(&conn, &[recounted]).unwrap();

        assert!(!written_at(&conn).starts_with("2001-01-01"));
        let stored: i64 = conn
            .query_row("SELECT agent_life_count FROM tick_assets", [], |r| r.get(0))
            .unwrap();
        assert_eq!(stored, 7);
    }

    #[test]
    fn changed_dem_timeline_metadata_rewrites_the_full_payload() {
        let conn = db();
        let mut original = asset(AssetFormat::Dem, 1, "match_r4.dem", 50);
        original.checkpoint_tick = Some(100);
        original.logical_start_tick = Some(120);
        original.logical_end_tick = Some(180);
        original.source_path = Some("match.dem.gz".into());
        original.source_bytes = Some(500);
        record_tick_assets(&conn, &[original.clone()]).unwrap();
        stamp(&conn, "2001-01-01 00:00:00");

        original.logical_end_tick = Some(181);
        record_tick_assets(&conn, &[original]).unwrap();

        assert!(!written_at(&conn).starts_with("2001-01-01"));
        let stored: i64 = conn
            .query_row("SELECT logical_end_tick FROM tick_assets", [], |row| row.get(0))
            .unwrap();
        assert_eq!(stored, 181);
    }

    #[test]
    fn repair_bulk_merge_handles_multiple_chunks_and_conflicts() {
        let conn = db();
        let mut existing = asset(AssetFormat::Dem, 7, "old.dem", 10);
        existing.demo_name = "match7".into();
        record_tick_assets(&conn, &[existing]).unwrap();

        let mut repairs = (0..450)
            .map(|number| {
                let mut value = asset(
                    AssetFormat::Dem,
                    number,
                    &format!("match{number}_r4.dem"),
                    100 + i64::from(number),
                );
                value.demo_name = format!("match{number}");
                value.checkpoint_tick = Some(100);
                value.logical_start_tick = Some(120);
                value.logical_end_tick = Some(180);
                value.source_path = Some(format!("match{number}.dem.gz"));
                value.source_bytes = Some(500);
                value
            })
            .collect::<Vec<_>>();
        repairs[7].path = "replacement.dem".into();
        repairs[7].size_bytes = 999;

        conn.execute("BEGIN TRANSACTION", []).unwrap();
        repair_tick_assets_in_transaction(&conn, &repairs).unwrap();
        conn.execute("COMMIT", []).unwrap();

        let (count, replacement_size, described): (i64, i64, i64) = conn
            .query_row(
                "SELECT COUNT(*),
                        MAX(CASE WHEN demo_name = 'match7' THEN size_bytes END),
                        COUNT(*) FILTER (WHERE checkpoint_tick = 100 AND source_bytes = 500)
                 FROM tick_assets",
                [],
                |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
            )
            .unwrap();
        assert_eq!(count, 450);
        assert_eq!(replacement_size, 999);
        assert_eq!(described, 450);
    }

    /// Two demos in one batch must not have their rows confused for one another, which is the
    /// failure mode of loading stored payloads keyed on anything less than the full key.
    #[test]
    fn assets_are_matched_per_demo() {
        let conn = db();
        let mut other = asset(AssetFormat::S2r, 1, "b.s2r", 50);
        other.demo_name = "demo2".to_string();
        record_tick_assets(&conn, &[asset(AssetFormat::S2r, 1, "a.s2r", 50), other]).unwrap();

        let paths: i64 = conn
            .query_row(
                "SELECT COUNT(DISTINCT path) FROM tick_assets WHERE collection_num = 1",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(paths, 2, "same collection_num in two demos are two assets");
    }

    #[test]
    fn missing_and_resized_files_are_detected() {
        let dir = tempfile::tempdir().unwrap();
        let present = dir.path().join("present.s2r");
        std::fs::write(&present, vec![0u8; 64]).unwrap();
        let resized = dir.path().join("resized.s2r");
        std::fs::write(&resized, vec![0u8; 8]).unwrap();

        let conn = db();
        record_tick_assets(
            &conn,
            &[
                asset(AssetFormat::S2r, 1, present.to_str().unwrap(), 64),
                asset(AssetFormat::S2r, 2, resized.to_str().unwrap(), 64),
                asset(
                    AssetFormat::S2r,
                    3,
                    dir.path().join("gone.s2r").to_str().unwrap(),
                    64,
                ),
            ],
        )
        .unwrap();

        let stale = find_missing_or_changed(&conn).unwrap();
        let nums: Vec<i32> = stale.iter().map(|(_, n, _)| *n).collect();
        assert!(!nums.contains(&1), "an intact file is not stale");
        assert!(nums.contains(&2), "a truncated file must be flagged");
        assert!(nums.contains(&3), "a missing file must be flagged");
    }
}

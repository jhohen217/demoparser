//! Reading and writing `tick_assets` rows.

use duckdb::{params, Connection, Result as DuckResult};
use interface::models::tick_asset::{AssetStatus, TickAsset};

/// Upsert asset rows. Re-running a collection replaces its rows rather than duplicating
/// them, so the table always reflects the most recent write attempt per format.
pub fn record_tick_assets(conn: &Connection, assets: &[TickAsset]) -> DuckResult<()> {
    if assets.is_empty() {
        return Ok(());
    }

    for asset in assets {
        conn.execute(
            "INSERT INTO tick_assets (
                demo_name, collection_num, collection_type, folder,
                format, format_version, path, size_bytes, checksum,
                status, grenade_traj, written_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT (demo_name, collection_num, format) DO UPDATE SET
                collection_type = excluded.collection_type,
                folder          = excluded.folder,
                format_version  = excluded.format_version,
                path            = excluded.path,
                size_bytes      = excluded.size_bytes,
                checksum        = excluded.checksum,
                status          = excluded.status,
                grenade_traj    = excluded.grenade_traj,
                written_at      = excluded.written_at",
            params![
                &asset.demo_name,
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
            ],
        )?;
    }

    Ok(())
}

/// Count assets by status for a format, for reporting and for reconciling the database
/// against what is actually on disk.
pub fn count_by_status(
    conn: &Connection,
    format: &str,
    status: AssetStatus,
) -> DuckResult<i64> {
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
        assert_eq!(count_by_status(&conn, "NPZ", AssetStatus::Complete).unwrap(), 1);
        assert_eq!(count_by_status(&conn, "S2R", AssetStatus::Complete).unwrap(), 1);
    }

    #[test]
    fn rewriting_a_collection_replaces_rather_than_duplicates() {
        let conn = db();
        record_tick_assets(&conn, &[asset(AssetFormat::S2r, 1, "a.s2r", 50)]).unwrap();

        let mut updated = asset(AssetFormat::S2r, 1, "a.s2r", 999);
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

        assert_eq!(count_by_status(&conn, "NPZ", AssetStatus::Complete).unwrap(), 0);
        assert_eq!(count_by_status(&conn, "NPZ", AssetStatus::Failed).unwrap(), 1);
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
                asset(AssetFormat::S2r, 3, dir.path().join("gone.s2r").to_str().unwrap(), 64),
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

use duckdb::{Connection, Result as DuckResult};

/// Configure DuckDB for optimal write performance
pub fn configure_performance(conn: &Connection) -> DuckResult<()> {
    // Note: PRAGMA synchronous is SQLite-specific and not supported by DuckDB
    // DuckDB handles transaction safety differently and doesn't need this setting

    // Increase memory limit for better performance
    conn.execute("PRAGMA memory_limit = '4GB'", [])?;

    // Increase checkpoint threshold to reduce I/O
    conn.execute("PRAGMA checkpoint_threshold = '1GB'", [])?;

    // Enable parallelism
    conn.execute("PRAGMA threads = 4", [])?;

    Ok(())
}

/// Initialize the database tables with proper constraints for upsert operations
pub fn initialize_tables(conn: &Connection) -> DuckResult<()> {
    // Configure performance settings
    configure_performance(conn)?;

    // Create manifest_info table with primary key and base path
    conn.execute(
        "CREATE TABLE IF NOT EXISTS manifest_info (
            type TEXT,
            folder TEXT,
            total_demos INTEGER,
            total_collections INTEGER,
            unique_steam_ids INTEGER,
            demo_base_path TEXT,
            last_updated TEXT,
            PRIMARY KEY (type, folder)
        )",
        [],
    )?;

    // Create map_totals table
    conn.execute(
        "CREATE TABLE IF NOT EXISTS map_totals (
            map_name TEXT PRIMARY KEY,
            count INTEGER
        )",
        [],
    )?;

    // Create weapon_totals table
    conn.execute(
        "CREATE TABLE IF NOT EXISTS weapon_totals (
            weapon TEXT PRIMARY KEY,
            count INTEGER,
            exclusive_count INTEGER
        )",
        [],
    )?;

    // Create kill_collections table with composite primary key for UP SERT
    // Added new columns for path optimization, grenade mode, and per-kill details
    conn.execute(
        "CREATE TABLE IF NOT EXISTS kill_collections (
            steam_id TEXT,
            demo_name TEXT,
            round INTEGER,
            type TEXT,
            collection_num INTEGER,
            col_total INTEGER,
            tick_duration INTEGER,
            map_name TEXT,
            game_version INTEGER,
            TickData INTEGER,
            GrenadeTraj INTEGER,
            tag TEXT,
            created_at TEXT,
            demo_relative_path TEXT,
            demo_source_drive TEXT,
            
            -- Killer Info
            killer_index INTEGER,
            killer_team TEXT,
            killer_name TEXT,
            killer_radius REAL,
            killer_move_distance REAL,
            start_kill_tick INTEGER,
            end_kill_tick INTEGER,
            
            -- Victim Info
            victim_team TEXT,
            victims_radius REAL,
            
            -- Round Info
            round_start_tick INTEGER,
            round_end_tick INTEGER,
            round_freeze_end INTEGER,
            
            -- Weapon & Kill summary
            weapons TEXT,
            weapons_id TEXT,
            kill_ticks TEXT,
            victims_index TEXT,
            victims_names TEXT,
            util_thrown TEXT,

            -- TickByTick Stats
            hits INTEGER,
            misses INTEGER,
            hit_rate REAL,
            weapons_formatted TEXT,
            
            -- Per-Kill Details (Arrays)
            killer_pos_x TEXT,
            killer_pos_y TEXT,
            killer_pos_z TEXT,
            killer_view_pitch TEXT,
            killer_view_yaw TEXT,
            victim_pos_x TEXT,
            victim_pos_y TEXT,
            victim_pos_z TEXT,
            victim_distance TEXT,
            ticks_between_kills TEXT,
            movement_between_kills TEXT,
            kill_weapon_ids TEXT,
            
            PRIMARY KEY (steam_id, demo_name, round)
        )",
        [],
    )?;

    // Check if columns exist and add them if not (migration)
    ensure_columns_exist(conn)?;

    Ok(())
}

/// Ensure new columns exist in the table (for existing DBs)
pub fn ensure_columns_exist(conn: &Connection) -> DuckResult<()> {
    // List of new columns to check and add if missing
    let columns = vec![
        ("demo_relative_path", "TEXT"),
        ("GrenadeTraj", "INTEGER"),
        ("TickData", "INTEGER"),
        ("created_at", "TEXT"),
        ("killer_pos_x", "TEXT"),
        ("killer_pos_y", "TEXT"),
        ("killer_pos_z", "TEXT"),
        ("killer_view_pitch", "TEXT"),
        ("killer_view_yaw", "TEXT"),
        ("victim_pos_x", "TEXT"),
        ("victim_pos_y", "TEXT"),
        ("victim_pos_z", "TEXT"),
        ("victim_distance", "TEXT"),
        ("ticks_between_kills", "TEXT"),
        ("movement_between_kills", "TEXT"),
        ("kill_weapon_ids", "TEXT"),
        ("hits", "INTEGER"),
        ("misses", "INTEGER"),
        ("hit_rate", "REAL"),
        ("weapons_formatted", "TEXT"),
        ("col_total", "INTEGER"),
        ("demo_source_drive", "TEXT"),
        ("victims_names", "TEXT"),
    ];

    for (col_name, col_type) in columns {
        // This is a bit hacky but effective: try to add column, ignore error if exists
        let sql = format!(
            "ALTER TABLE kill_collections ADD COLUMN {} {}",
            col_name, col_type
        );
        let _ = conn.execute(&sql, []);
    }

    // Check manifest_info for demo_base_path
    let _ = conn.execute(
        "ALTER TABLE manifest_info ADD COLUMN demo_base_path TEXT",
        [],
    );

    Ok(())
}

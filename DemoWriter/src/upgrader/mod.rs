//! Trimming adapters, replay verification and optional legacy inspection recovery.

pub mod assets;
pub mod effects;
pub(crate) mod embedded;
pub mod pipeline;
pub mod repair;
pub mod schema;
pub mod wire;

pub use pipeline::{
    discover_batch_demos, read_demo_protocol_from_file, resolve_worker_count, upgrade_batch,
    upgrade_batch_with_progress, upgrade_clip_bytes, upgrade_clip_in_place, upgrade_demo_bytes,
    upgrade_demo_bytes_with_progress, upgrade_demo_to_path_with_progress, upgrade_paths_in_place,
    upgrade_single, BatchItemResult, BatchSummary, InPlaceUpgradeOutcome, StageTimings,
    UpgradeConfig, UpgradeProgress, UpgradeReceipt, UpgradedDemoData, UpgradedDemoMeta,
    UpgraderContext, ClipConverter, LAST_LEGACY_PROTOCOL, AG2_PROTOCOL_CUTOFF, MIN_PRE_AG2_PROTOCOL, TARGET_PROTOCOL,
};

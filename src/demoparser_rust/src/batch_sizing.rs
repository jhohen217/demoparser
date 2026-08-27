//! Choosing how many demos to hold in flight at once.
//!
//! Demos are processed one per parsing thread, so the batch size was previously just the
//! thread count. That is a CPU-shaped answer to a question that is partly about memory: a
//! machine with many cores and modest RAM would put one decompressed demo per core into
//! memory simultaneously. A 24-core box with 16 GB and 400 MB demos would try to hold
//! ~9.6 GB of demo bytes and start swapping, which is slower than using fewer threads.
//!
//! This picks the smaller of what the CPU can use and what memory can hold, and explains
//! the choice so a surprising batch size is diagnosable rather than mysterious.

use std::path::Path;

/// Fraction of currently-available RAM we are willing to fill with in-flight demos.
/// The rest is left for the OS page cache, DuckDB, and the parse working set.
const MEMORY_HEADROOM: f64 = 0.6;

/// Compressed demos expand when decompressed. CS2 `.gz`/`.zst` demos typically expand
/// around 3-4x, so a compressed file's on-disk size understates its memory cost.
const COMPRESSED_EXPANSION: f64 = 4.0;

/// Parsing allocates on top of the demo bytes (entity state, dataframes, output buffers).
/// Expressed as a multiple of the decompressed demo size.
const PARSE_OVERHEAD: f64 = 0.5;

/// How the batch size was arrived at, for logging.
#[derive(Debug, Clone, PartialEq)]
pub enum BatchSizeReason {
    /// Operator pinned it in config. `clamped` is true when the requested value exceeded
    /// the parsing pool size and was reduced - worth saying out loud, since otherwise a
    /// configured 96 silently becoming 16 looks like the setting being ignored.
    Manual {
        chosen: usize,
        requested: usize,
        clamped: bool,
    },
    /// Memory was the binding constraint.
    MemoryLimited {
        chosen: usize,
        cpu_threads: usize,
        available_bytes: u64,
        per_demo_bytes: u64,
    },
    /// CPU was the binding constraint, which is the healthy case.
    CpuLimited { chosen: usize },
    /// Memory could not be measured, so the CPU count stands unmodified.
    MemoryUnknown { chosen: usize },
}

impl BatchSizeReason {
    pub fn chosen(&self) -> usize {
        match self {
            BatchSizeReason::Manual { chosen, .. } => *chosen,
            BatchSizeReason::MemoryLimited { chosen, .. } => *chosen,
            BatchSizeReason::CpuLimited { chosen } => *chosen,
            BatchSizeReason::MemoryUnknown { chosen } => *chosen,
        }
    }

    pub fn describe(&self) -> String {
        match self {
            BatchSizeReason::Manual {
                chosen,
                requested,
                clamped,
            } => {
                if *clamped {
                    format!(
                        "{chosen} demos in flight (max_concurrent_files requested {requested}, \
                         reduced to the {chosen} parsing threads available)"
                    )
                } else {
                    format!("{chosen} demos in flight (pinned by max_concurrent_files)")
                }
            }
            BatchSizeReason::MemoryLimited {
                chosen,
                cpu_threads,
                available_bytes,
                per_demo_bytes,
            } => format!(
                "{chosen} demos in flight (memory-limited: {} available, ~{} per demo; \
                 {cpu_threads} parsing threads would need more than the headroom allows)",
                human_bytes(*available_bytes),
                human_bytes(*per_demo_bytes),
            ),
            BatchSizeReason::CpuLimited { chosen } => {
                format!("{chosen} demos in flight (one per parsing thread; memory is ample)")
            }
            BatchSizeReason::MemoryUnknown { chosen } => format!(
                "{chosen} demos in flight (one per parsing thread; \
                 available memory could not be determined)"
            ),
        }
    }
}

fn human_bytes(bytes: u64) -> String {
    const GB: f64 = 1024.0 * 1024.0 * 1024.0;
    const MB: f64 = 1024.0 * 1024.0;
    if bytes as f64 >= GB {
        format!("{:.1} GB", bytes as f64 / GB)
    } else {
        format!("{:.0} MB", bytes as f64 / MB)
    }
}

fn is_compressed(path: &Path) -> bool {
    matches!(
        path.extension().and_then(|e| e.to_str()),
        Some("gz") | Some("zst")
    )
}

/// Estimated peak memory for one in-flight demo, from its on-disk size.
///
/// Uses the largest demo rather than the average: the batch is sized so that even a batch
/// of worst-case demos fits, because getting this wrong means swapping, not just slowness.
pub fn estimate_per_demo_bytes(demo_paths: &[impl AsRef<Path>]) -> Option<u64> {
    let mut worst: u64 = 0;
    for path in demo_paths {
        let path = path.as_ref();
        let Ok(meta) = std::fs::metadata(path) else {
            continue;
        };
        let on_disk = meta.len() as f64;
        let decompressed = if is_compressed(path) {
            on_disk * COMPRESSED_EXPANSION
        } else {
            on_disk
        };
        let total = decompressed * (1.0 + PARSE_OVERHEAD);
        worst = worst.max(total as u64);
    }
    (worst > 0).then_some(worst)
}

/// Decide how many demos to process concurrently.
///
/// `manual` is the operator override: `None` or `Some(0)` means auto-detect.
pub fn choose_batch_size(
    cpu_threads: usize,
    manual: Option<usize>,
    available_memory: Option<u64>,
    per_demo_bytes: Option<u64>,
) -> BatchSizeReason {
    let cpu_threads = cpu_threads.max(1);

    if let Some(n) = manual {
        if n > 0 {
            // More demos in flight than parsing threads buys nothing and costs memory.
            let chosen = n.min(cpu_threads).max(1);
            return BatchSizeReason::Manual {
                chosen,
                requested: n,
                clamped: chosen != n,
            };
        }
    }

    let (Some(available), Some(per_demo)) = (available_memory, per_demo_bytes) else {
        return BatchSizeReason::MemoryUnknown {
            chosen: cpu_threads,
        };
    };
    if per_demo == 0 {
        return BatchSizeReason::MemoryUnknown {
            chosen: cpu_threads,
        };
    }

    let budget = (available as f64 * MEMORY_HEADROOM) as u64;
    // Always allow at least one demo: refusing to work is worse than swapping a little.
    let memory_cap = (budget / per_demo).max(1) as usize;

    if memory_cap >= cpu_threads {
        BatchSizeReason::CpuLimited {
            chosen: cpu_threads,
        }
    } else {
        BatchSizeReason::MemoryLimited {
            chosen: memory_cap,
            cpu_threads,
            available_bytes: available,
            per_demo_bytes: per_demo,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const GB: u64 = 1024 * 1024 * 1024;
    const MB: u64 = 1024 * 1024;

    #[test]
    fn plenty_of_memory_leaves_the_cpu_in_charge() {
        // 64 GB, 400 MB demos, 24 threads -> memory is not the constraint
        let r = choose_batch_size(24, None, Some(64 * GB), Some(600 * MB));
        assert_eq!(r.chosen(), 24);
        assert!(matches!(r, BatchSizeReason::CpuLimited { .. }));
    }

    #[test]
    fn many_cores_and_little_memory_is_capped() {
        // 16 GB available, 600 MB per demo, 24 threads.
        // budget = 9.6 GB -> 16 demos, below the 24 threads.
        let r = choose_batch_size(24, None, Some(16 * GB), Some(600 * MB));
        assert!(r.chosen() < 24, "must not run one demo per core here");
        assert!(matches!(r, BatchSizeReason::MemoryLimited { .. }));
    }

    /// Refusing to work is worse than being tight on memory.
    #[test]
    fn always_allows_at_least_one_demo() {
        let r = choose_batch_size(8, None, Some(256 * MB), Some(4 * GB));
        assert_eq!(r.chosen(), 1);
    }

    #[test]
    fn a_manual_setting_wins_but_cannot_exceed_the_thread_count() {
        let exact = choose_batch_size(8, Some(4), Some(64 * GB), Some(MB));
        assert_eq!(exact.chosen(), 4);
        assert!(matches!(
            exact,
            BatchSizeReason::Manual { clamped: false, .. }
        ));

        let over = choose_batch_size(8, Some(999), Some(64 * GB), Some(MB));
        assert_eq!(
            over.chosen(),
            8,
            "more demos than threads buys nothing and costs memory"
        );
        assert!(
            matches!(
                over,
                BatchSizeReason::Manual {
                    clamped: true,
                    requested: 999,
                    ..
                }
            ),
            "clamping must be reported, not silent"
        );
        assert!(
            over.describe().contains("999"),
            "the message should name the requested value"
        );
    }

    #[test]
    fn zero_or_absent_means_auto() {
        let auto = choose_batch_size(24, None, Some(16 * GB), Some(600 * MB));
        let zero = choose_batch_size(24, Some(0), Some(16 * GB), Some(600 * MB));
        assert_eq!(auto.chosen(), zero.chosen());
        assert!(matches!(zero, BatchSizeReason::MemoryLimited { .. }));
    }

    #[test]
    fn unmeasurable_memory_falls_back_to_the_cpu_count() {
        let r = choose_batch_size(12, None, None, Some(600 * MB));
        assert_eq!(r.chosen(), 12);
        assert!(matches!(r, BatchSizeReason::MemoryUnknown { .. }));

        let r = choose_batch_size(12, None, Some(16 * GB), None);
        assert_eq!(r.chosen(), 12);
    }

    #[test]
    fn compressed_demos_are_estimated_larger_than_their_file_size() {
        let dir = tempfile::tempdir().unwrap();
        let plain = dir.path().join("a.dem");
        std::fs::write(&plain, vec![0u8; 1024]).unwrap();
        let packed = dir.path().join("b.dem.gz");
        std::fs::write(&packed, vec![0u8; 1024]).unwrap();

        let plain_est = estimate_per_demo_bytes(&[plain]).unwrap();
        let packed_est = estimate_per_demo_bytes(&[packed]).unwrap();

        assert!(
            packed_est > plain_est,
            "a compressed demo costs more memory than its on-disk size suggests"
        );
    }

    /// The batch must fit even if the largest demo lands in it, so sizing follows the
    /// worst case rather than the average.
    #[test]
    fn estimation_follows_the_largest_demo() {
        let dir = tempfile::tempdir().unwrap();
        let small = dir.path().join("small.dem");
        std::fs::write(&small, vec![0u8; 1024]).unwrap();
        let big = dir.path().join("big.dem");
        std::fs::write(&big, vec![0u8; 8192]).unwrap();

        let est = estimate_per_demo_bytes(&[small, big]).unwrap();
        assert_eq!(est, (8192.0 * 1.5) as u64);
    }

    #[test]
    fn no_readable_demos_yields_no_estimate() {
        let missing = std::path::PathBuf::from("does-not-exist.dem");
        assert!(estimate_per_demo_bytes(&[missing]).is_none());
    }
}

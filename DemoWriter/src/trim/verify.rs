//! Verification, hashing, and crash-safe atomic publication for trimmed demo clips.

use crate::frame::CMD_FULL_PACKET;
use crate::index::DemoIndex;
use crate::rounds;
use anyhow::{bail, Context, Result};
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

static TEMP_SEQ: AtomicU64 = AtomicU64::new(0);

pub(crate) struct VerifiedClipBytes {
    pub index: DemoIndex,
    pub first_full_tick: Option<i32>,
    pub checksum: String,
    pub rounds_visible: Option<usize>,
}

pub fn fnv1a64(bytes: &[u8]) -> String {
    let mut hash = 0xcbf29ce484222325_u64;
    for byte in bytes {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x100000001b3);
    }
    format!("{hash:016x}")
}

pub(crate) fn verify_clip_bytes(
    bytes: &[u8],
    expected_checkpoint_tick: Option<i32>,
    parse_check: bool,
) -> Result<VerifiedClipBytes> {
    let (index_res, precomputed_checksum) = if !parse_check {
        let (idx_res, hash) = rayon::join(
            || DemoIndex::build(bytes).context("output is not frame-aligned"),
            || fnv1a64(bytes),
        );
        (idx_res, Some(hash))
    } else {
        (
            DemoIndex::build(bytes).context("output is not frame-aligned"),
            None,
        )
    };
    let out_index = index_res?;
    let failed_checks = out_index
        .structural_report()
        .into_iter()
        .filter(|check| !check.passed)
        .map(|check| format!("{}: {}", check.name, check.detail))
        .collect::<Vec<_>>();
    if !failed_checks.is_empty() {
        bail!("structural verification failed ({})", failed_checks.join("; "));
    }
    let first_full_tick = out_index
        .frames
        .iter()
        .find(|frame| frame.cmd == CMD_FULL_PACKET)
        .map(|frame| frame.tick());
    if let Some(expected) = expected_checkpoint_tick {
        if first_full_tick != Some(expected) {
            bail!(
                "first DEM_FullPacket is {:?}, expected checkpoint tick {}",
                first_full_tick,
                expected
            );
        }
    }
    let (rounds_visible, checksum) = if parse_check {
        let (rounds_res, checksum) = rayon::join(
            || {
                rounds::parse_rounds(bytes)
                    .context("output does not reparse")
                    .map(|rounds| rounds.len())
            },
            || fnv1a64(bytes),
        );
        (Some(rounds_res?), checksum)
    } else {
        (
            None,
            precomputed_checksum.unwrap_or_else(|| fnv1a64(bytes)),
        )
    };
    Ok(VerifiedClipBytes {
        index: out_index,
        first_full_tick,
        checksum,
        rounds_visible,
    })
}

pub(crate) fn publish_verified(temp: &Path, destination: &Path, force: bool) -> Result<()> {
    publish_verified_with(temp, destination, force, |from, to| {
        std::fs::rename(from, to)
    })
}

pub(crate) fn publish_verified_with<R>(
    temp: &Path,
    destination: &Path,
    force: bool,
    mut rename: R,
) -> Result<()>
where
    R: FnMut(&Path, &Path) -> std::io::Result<()>,
{
    let backup = destination.with_file_name(format!(
        "{}.replaced",
        destination
            .file_name()
            .map(|value| value.to_string_lossy())
            .unwrap_or_else(|| "output.dem".into())
    ));

    // Recover either crash boundary from a previous replacement. With both files present the new
    // destination was published and the backup is stale; with only the backup present, restore it.
    // The stable backup name makes that recovery possible across process restarts, but assumes
    // callers serialize publication to a destination: concurrent writers for one clip would share
    // this recovery file. DemoWriter serializes writes within a process; external callers must not
    // publish the same destination from multiple processes at once.
    if backup.exists() {
        if destination.exists() {
            std::fs::remove_file(&backup).with_context(|| {
                format!(
                    "could not remove stale replacement backup {}",
                    backup.display()
                )
            })?;
        } else {
            rename(&backup, destination).with_context(|| {
                format!(
                    "could not restore replacement backup {} to {}",
                    backup.display(),
                    destination.display()
                )
            })?;
        }
    }

    if !destination.exists() {
        return rename(temp, destination).with_context(|| {
            format!(
                "could not move {} to {}",
                temp.display(),
                destination.display()
            )
        });
    }
    if !force {
        bail!(
            "{} already exists (enable force to overwrite)",
            destination.display()
        );
    }

    // Windows rename cannot replace an existing file. Move the old clip aside first and restore
    // it if publication fails, so --force never turns a rename error into data loss.
    rename(destination, &backup).with_context(|| {
        format!(
            "could not preserve existing output {} before replacement",
            destination.display()
        )
    })?;
    if let Err(error) = rename(temp, destination) {
        let restore = rename(&backup, destination);
        bail!(
            "could not publish verified output {}: {}; restoring the previous output {}",
            destination.display(),
            error,
            if restore.is_ok() {
                "succeeded"
            } else {
                "failed"
            }
        );
    }
    let _ = std::fs::remove_file(backup);
    Ok(())
}

fn build_temp_path(destination: &Path) -> (PathBuf, PathBuf) {
    let dir = destination
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .to_path_buf();
    let seq = TEMP_SEQ.fetch_add(1, Ordering::Relaxed);
    let temp_path = dir.join(format!(
        "{}.partial-{}-{}",
        destination
            .file_name()
            .map(|n| n.to_string_lossy().to_string())
            .unwrap_or_else(|| "output.dem".to_string()),
        std::process::id(),
        seq
    ));
    (dir, temp_path)
}

fn write_temp_file(temp_path: &Path, bytes: &[u8], sync_output: bool) -> Result<()> {
    let mut file = File::create(temp_path)
        .with_context(|| format!("could not create {}", temp_path.display()))?;
    if let Err(err) = file
        .write_all(bytes)
        .and_then(|_| file.flush())
        .and_then(|_| if sync_output { file.sync_all() } else { Ok(()) })
    {
        drop(file);
        let _ = fs::remove_file(temp_path);
        return Err(err.into());
    }
    drop(file);
    Ok(())
}

pub(crate) fn write_bytes_and_publish(
    bytes: &[u8],
    destination: &Path,
    force: bool,
    sync_output: bool,
) -> Result<()> {
    let (dir, temp_path) = build_temp_path(destination);
    fs::create_dir_all(&dir).ok();
    write_temp_file(&temp_path, bytes, sync_output)?;
    if let Err(err) = publish_verified(&temp_path, destination, force) {
        let _ = fs::remove_file(&temp_path);
        return Err(err);
    }
    Ok(())
}

pub(crate) fn verify_and_publish_bytes(
    bytes: &[u8],
    expected_checkpoint_tick: Option<i32>,
    parse_check: bool,
    destination: &Path,
    force: bool,
    sync_output: bool,
) -> Result<VerifiedClipBytes> {
    let (dir, temp_path) = build_temp_path(destination);
    fs::create_dir_all(&dir).ok();
    let (verify_res, write_res) = rayon::join(
        || verify_clip_bytes(bytes, expected_checkpoint_tick, parse_check),
        || write_temp_file(&temp_path, bytes, sync_output),
    );
    let checked = match (verify_res, write_res) {
        (Ok(checked), Ok(())) => checked,
        (Err(err), _) | (_, Err(err)) => {
            let _ = fs::remove_file(&temp_path);
            return Err(err);
        }
    };
    if let Err(err) = publish_verified(&temp_path, destination, force) {
        let _ = fs::remove_file(&temp_path);
        return Err(err);
    }
    Ok(checked)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::sync::atomic::AtomicUsize;

    static TEMP_ID: AtomicUsize = AtomicUsize::new(0);

    fn temp_directory() -> PathBuf {
        let directory = std::env::temp_dir().join(format!(
            "demo-writer-publish-test-{}-{}",
            std::process::id(),
            TEMP_ID.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir_all(&directory).unwrap();
        directory
    }

    #[test]
    fn verified_publish_replaces_an_existing_clip() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&destination, b"old").unwrap();

        publish_verified(&temp, &destination, true).unwrap();

        assert_eq!(std::fs::read(&destination).unwrap(), b"new");
        assert!(!temp.exists());
        assert!(!directory.join("clip.dem.replaced").exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn failed_second_rename_restores_the_existing_clip() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&destination, b"old").unwrap();
        let mut calls = 0;

        let result = publish_verified_with(&temp, &destination, true, |from, to| {
            calls += 1;
            if calls == 2 {
                Err(std::io::Error::other("induced publication failure"))
            } else {
                std::fs::rename(from, to)
            }
        });

        assert!(result.is_err());
        assert_eq!(std::fs::read(&destination).unwrap(), b"old");
        assert_eq!(std::fs::read(&temp).unwrap(), b"new");
        assert!(!directory.join("clip.dem.replaced").exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn stale_backup_is_removed_before_replacing_published_clip() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        let backup = directory.join("clip.dem.replaced");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&destination, b"published-before-crash").unwrap();
        std::fs::write(&backup, b"stale-old").unwrap();

        publish_verified(&temp, &destination, true).unwrap();

        assert_eq!(std::fs::read(&destination).unwrap(), b"new");
        assert!(!temp.exists());
        assert!(!backup.exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn backup_without_destination_is_restored_before_replacement() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        let backup = directory.join("clip.dem.replaced");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&backup, b"old-before-crash").unwrap();

        publish_verified(&temp, &destination, true).unwrap();

        assert_eq!(std::fs::read(&destination).unwrap(), b"new");
        assert!(!temp.exists());
        assert!(!backup.exists());
        std::fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn backup_only_recovery_preserves_old_clip_without_force() {
        let directory = temp_directory();
        let temp = directory.join("new.partial");
        let destination = directory.join("clip.dem");
        let backup = directory.join("clip.dem.replaced");
        std::fs::write(&temp, b"new").unwrap();
        std::fs::write(&backup, b"old-before-crash").unwrap();

        let result = publish_verified(&temp, &destination, false);

        assert!(result.is_err());
        assert_eq!(std::fs::read(&destination).unwrap(), b"old-before-crash");
        assert_eq!(std::fs::read(&temp).unwrap(), b"new");
        assert!(!backup.exists());
        std::fs::remove_dir_all(directory).unwrap();
    }
}

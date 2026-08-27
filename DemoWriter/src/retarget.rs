//! Experimental: rewrite which map a demo asks the client to load.
//!
//! Map identity lives in three places, and only the last actually loads anything:
//!   * `DEM_FileHeader.map_name`        — metadata, what the UI shows
//!   * `svc_ServerInfo.map_name`        — session metadata
//!   * `CNETMsg_SpawnGroup_Load`        — the world the engine actually loads
//!
//! Note this cannot make a demo *make sense* on another map: entity positions are
//! coordinates in the original map's space. It is meaningful only for pointing a demo at a
//! different copy of the same map — an official map instead of a workshop addon, say.

use crate::bitwriter::{self, NetMessage};
use crate::frame::*;
use crate::index::DemoIndex;
use anyhow::{bail, Context, Result};
use csgoproto::{
    CDemoFileHeader, CDemoPacket, CnetMsgSignonState, CnetMsgSpawnGroupLoad, CsvcMsgServerInfo,
};
use prost::Message;
use std::fs::File;
use std::io::{BufWriter, Seek, SeekFrom, Write};
use std::path::Path;

const SVC_SERVER_INFO: u32 = 40;
const NET_SPAWN_GROUP_LOAD: u32 = 8;
const NET_SIGNON_STATE: u32 = 7;

pub struct RetargetOptions<'a> {
    pub map: &'a str,
    /// Workshop published file id. CS2 identifies workshop maps as
    /// `@workshop/<pubfileid>/<mapname>`; the id goes in the addon fields and is what the
    /// client feeds to its addon-download loop. Note the engine always resolves an id to
    /// the item's latest version — `host_workshop_map` says so in its own help text — so
    /// this selects a copy, never a version.
    pub addon: Option<&'a str>,
    /// Replacement world name for prefab spawn groups (skybox and friends). When absent,
    /// prefab spawn groups belonging to the old map are dropped.
    pub sky: Option<&'a str>,
    /// Keep the resource manifests. They list the old map's assets, so clearing them is
    /// usually what you want.
    pub keep_manifests: bool,
}

pub struct RetargetReport {
    pub output_bytes: u64,
    pub file_header_patched: bool,
    pub server_info_patched: usize,
    pub spawn_groups_patched: usize,
    pub spawn_groups_dropped: usize,
    pub signon_states_patched: usize,
    pub packets_rewritten: usize,
}

fn patch_messages(
    messages: &mut Vec<NetMessage>,
    options: &RetargetOptions,
    old_map: &str,
    report: &mut RetargetReport,
) -> Result<bool> {
    let mut changed = false;
    let mut keep = Vec::with_capacity(messages.len());

    for message in messages.drain(..) {
        match message.msg_type {
            SVC_SERVER_INFO => {
                let mut info = CsvcMsgServerInfo::decode(&message.payload[..])
                    .context("decoding svc_ServerInfo")?;
                info.map_name = Some(options.map.to_string());
                if let Some(addon) = options.addon {
                    info.addon_name = Some(addon.to_string());
                }
                // The session config carries its own copy, which drives the loading-screen
                // title and the maps/<name>_camera_nodes.kv3 lookup.
                if let Some(config) = info.game_session_config.as_mut() {
                    if config.s1_mapname.as_deref() == Some(old_map) {
                        config.s1_mapname = Some(options.map.to_string());
                    }
                }
                if !options.keep_manifests {
                    info.game_session_manifest = None;
                }
                let mut payload = Vec::with_capacity(info.encoded_len());
                info.encode(&mut payload)?;
                report.server_info_patched += 1;
                changed = true;
                keep.push(NetMessage {
                    msg_type: message.msg_type,
                    payload,
                });
            }
            NET_SPAWN_GROUP_LOAD => {
                let mut load = CnetMsgSpawnGroupLoad::decode(&message.payload[..])
                    .context("decoding CNETMsg_SpawnGroup_Load")?;
                let world = load.worldname().to_string();
                let is_main = world == old_map;
                let is_old_prefab = world.contains(old_map) && !is_main;

                if is_main {
                    load.worldname = Some(options.map.to_string());
                    if let Some(lump) = load.entitylumpname.clone() {
                        load.entitylumpname = Some(lump.replace(old_map, options.map));
                    }
                } else if is_old_prefab {
                    match options.sky {
                        Some(sky) => load.worldname = Some(sky.to_string()),
                        None => {
                            report.spawn_groups_dropped += 1;
                            changed = true;
                            continue; // drop it entirely
                        }
                    }
                } else {
                    // map-independent prefab (team intros, end_of_match) — leave alone
                    keep.push(message);
                    continue;
                }

                if !options.keep_manifests {
                    load.spawngroupmanifest = None;
                }
                let mut payload = Vec::with_capacity(load.encoded_len());
                load.encode(&mut payload)?;
                report.spawn_groups_patched += 1;
                changed = true;
                keep.push(NetMessage {
                    msg_type: message.msg_type,
                    payload,
                });
            }
            NET_SIGNON_STATE => {
                let mut state = CnetMsgSignonState::decode(&message.payload[..])
                    .context("decoding CNETMsg_SignonState")?;
                let mut touched = false;
                if state.map_name.as_deref() == Some(old_map) {
                    state.map_name = Some(options.map.to_string());
                    touched = true;
                }
                if let Some(addon) = options.addon {
                    state.addons = Some(addon.to_string());
                    touched = true;
                }
                if touched {
                    let mut payload = Vec::with_capacity(state.encoded_len());
                    state.encode(&mut payload)?;
                    report.signon_states_patched += 1;
                    changed = true;
                    keep.push(NetMessage {
                        msg_type: message.msg_type,
                        payload,
                    });
                } else {
                    keep.push(message);
                }
            }
            _ => keep.push(message),
        }
    }

    *messages = keep;
    Ok(changed)
}

pub fn retarget(
    demo: &[u8],
    index: &DemoIndex,
    options: &RetargetOptions,
    destination: &Path,
) -> Result<RetargetReport> {
    let header_frame = index
        .frames
        .iter()
        .find(|f| f.cmd == CMD_FILE_HEADER)
        .ok_or_else(|| anyhow::anyhow!("demo has no DEM_FileHeader"))?;
    let old_map = CDemoFileHeader::decode(header_frame.payload(demo))
        .context("decoding DEM_FileHeader")?
        .map_name()
        .to_string();
    if old_map.is_empty() {
        bail!("source demo does not name a map");
    }
    if old_map == options.map {
        bail!("source demo is already on {}", options.map);
    }

    let mut report = RetargetReport {
        output_bytes: 0,
        file_header_patched: false,
        server_info_patched: 0,
        spawn_groups_patched: 0,
        spawn_groups_dropped: 0,
        signon_states_patched: 0,
        packets_rewritten: 0,
    };

    let file =
        File::create(destination).with_context(|| format!("creating {}", destination.display()))?;
    let mut out = BufWriter::with_capacity(1 << 20, file);
    let mut offset: u64 = 0;
    let mut file_info_offset = 0u64;
    let mut spawn_groups_offset = 0u64;

    out.write_all(MAGIC)?;
    out.write_all(&0u32.to_le_bytes())?;
    out.write_all(&0u32.to_le_bytes())?;
    offset += HEADER_LEN as u64;

    for frame in &index.frames {
        if frame.cmd == CMD_FILE_INFO {
            file_info_offset = offset;
        }
        if frame.cmd == CMD_SPAWN_GROUPS && index.stop.map(|s| frame.index > s).unwrap_or(false) {
            spawn_groups_offset = offset;
        }

        // FileHeader: metadata only, but keep it consistent with what we load.
        if frame.cmd == CMD_FILE_HEADER && !frame.compressed {
            let mut header = CDemoFileHeader::decode(frame.payload(demo))?;
            header.map_name = Some(options.map.to_string());
            if let Some(addon) = options.addon {
                header.addons = Some(addon.to_string());
            }
            let mut payload = Vec::with_capacity(header.encoded_len());
            header.encode(&mut payload)?;
            let head = frame_header(frame.cmd, false, frame.tick_raw, payload.len() as u32);
            out.write_all(&head)?;
            out.write_all(&payload)?;
            offset += head.len() as u64 + payload.len() as u64;
            report.file_header_patched = true;
            continue;
        }

        let touchable = frame.cmd == CMD_SIGNON_PACKET || frame.cmd == CMD_PACKET;
        if touchable {
            let raw = frame.payload(demo);
            let decoded = if frame.compressed {
                snap::raw::Decoder::new().decompress_vec(raw).ok()
            } else {
                Some(raw.to_vec())
            };
            if let Some(decoded) = decoded {
                if let Ok(packet) = CDemoPacket::decode(&decoded[..]) {
                    if let Some(data) = packet.data.clone() {
                        let mut messages = bitwriter::read_messages(&data)?;
                        let changed =
                            patch_messages(&mut messages, options, &old_map, &mut report)?;
                        if changed {
                            let rebuilt = bitwriter::write_messages(&messages);
                            let new_packet = CDemoPacket {
                                data: Some(rebuilt.into()),
                            };
                            let mut payload = Vec::with_capacity(new_packet.encoded_len());
                            new_packet.encode(&mut payload)?;
                            // Written uncompressed: simpler, and the size change is tiny.
                            let head = frame_header(
                                frame.cmd,
                                false,
                                frame.tick_raw,
                                payload.len() as u32,
                            );
                            out.write_all(&head)?;
                            out.write_all(&payload)?;
                            offset += head.len() as u64 + payload.len() as u64;
                            report.packets_rewritten += 1;
                            continue;
                        }
                    }
                }
            }
        }

        out.write_all(frame.bytes(demo))?;
        offset += frame.total_len();
    }

    if offset > u32::MAX as u64 {
        bail!("output exceeds the u32 range the short-header pointers use");
    }

    let mut file = out.into_inner().context("flushing output")?;
    file.seek(SeekFrom::Start(8))?;
    file.write_all(&(file_info_offset as u32).to_le_bytes())?;
    file.write_all(&(spawn_groups_offset as u32).to_le_bytes())?;
    file.flush()?;
    file.sync_all()?;

    report.output_bytes = offset;
    Ok(report)
}

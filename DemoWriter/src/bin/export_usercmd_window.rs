// Read-only, command-order export of one pawn's recorded usercmd window.
//
// Usage: export_usercmd_window DEMO PAWN FIRST_TICK LAST_TICK [--pawn-handle HANDLE]

#[path = "../bitwriter.rs"]
mod bitwriter;
#[path = "../frame.rs"]
mod frame;
#[path = "../index.rs"]
mod index;

use anyhow::{bail, Context, Result};
use csgoproto::{CDemoFullPacket, CDemoPacket, CsgoUserCmdPb, CsvcMsgUserCommands};
use frame::{CMD_FULL_PACKET, CMD_PACKET, CMD_SIGNON_PACKET};
use index::DemoIndex;
use prost::Message;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

const SVC_USER_CMDS: u32 = 76;
// CEntityHandle uses fourteen index bits in these demo packets. In particular,
// pawn 152's handle is 0x194098: masking fifteen bits would select 16536.
const ENTITY_INDEX_MASK: u32 = 0x3fff;
const INVALID_ENTITY_HANDLE: u32 = 0x00ff_ffff;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct SelectedCommand {
    tick: i32,
    slot: i32,
    handle: u32,
}

#[derive(Debug, PartialEq, Eq)]
struct SelectionSummary {
    handle: u32,
    slot: i32,
    missing_ticks: Vec<i32>,
    duplicate_ticks: Vec<i32>,
}

#[derive(Clone, Debug, Deserialize)]
struct EntityEvent {
    tick: i32,
    entity: i32,
    class_id: u32,
    class_name: String,
    serial: u32,
    kind: String,
    checkpoint: bool,
}

#[derive(Debug, PartialEq, Eq)]
struct LifecycleProof {
    create_tick: i32,
    checkpoint_tick: Option<i32>,
    serial: u32,
    class_id: u32,
}

fn validate_lifecycle(
    events: &[EntityEvent],
    pawn: i32,
    first: i32,
    last: i32,
    handle: u32,
) -> Result<LifecycleProof> {
    let expected_serial = handle >> 14;
    let mut active = None;
    let mut create_tick = None;
    let mut checkpoint_tick = None;
    let mut active_at_first = None;
    let mut captured_first = false;
    for event in events
        .iter()
        .filter(|event| event.entity == pawn && event.tick <= last)
    {
        if event.tick > first && !captured_first {
            active_at_first = active;
            captured_first = true;
        }
        match event.kind.as_str() {
            "create" => {
                if event.class_name != "CCSPlayerPawn" {
                    bail!(
                        "pawn {pawn} has class {} at tick {}",
                        event.class_name,
                        event.tick
                    );
                }
                if event.checkpoint {
                    checkpoint_tick = Some(event.tick);
                } else {
                    create_tick = Some(event.tick);
                }
                active = Some((event.serial, event.class_id));
            }
            "delete" => active = None,
            other => bail!("unexpected entity event kind {other}"),
        }
        if event.tick >= first && active.map(|(serial, _)| serial) != Some(expected_serial) {
            bail!(
                "pawn {pawn} lifecycle changes within ticks {first}..={last} at tick {}",
                event.tick
            );
        }
    }
    if !captured_first {
        active_at_first = active;
    }
    if active_at_first.map(|(serial, _)| serial) != Some(expected_serial) {
        bail!("pawn {pawn} has no matching packet creation at first tick {first}");
    }
    let (serial, class_id) = active.context("no live pawn creation through the selected window")?;
    if serial != expected_serial {
        bail!("pawn {pawn} usercmd serial {expected_serial} differs from packet create serial {serial}");
    }
    Ok(LifecycleProof {
        create_tick: create_tick.context("no non-checkpoint pawn create")?,
        checkpoint_tick,
        serial,
        class_id,
    })
}

fn entity_index(handle: u32) -> i32 {
    (handle & ENTITY_INDEX_MASK) as i32
}

fn validate_selection(
    selected: &[SelectedCommand],
    pawn: i32,
    first: i32,
    last: i32,
    expected_handle: Option<u32>,
) -> Result<SelectionSummary> {
    validate_selection_mode(selected, pawn, first, last, expected_handle, false)
}

/// Lenient mode keeps whole-demo exports usable: duplicate and missing ticks are
/// reported instead of rejected. Identity, order and handle checks stay strict.
fn validate_selection_mode(
    selected: &[SelectedCommand],
    pawn: i32,
    first: i32,
    last: i32,
    expected_handle: Option<u32>,
    lenient: bool,
) -> Result<SelectionSummary> {
    if !(0..=ENTITY_INDEX_MASK as i32).contains(&pawn) || first < 0 || first > last {
        bail!("expected pawn in 0..={ENTITY_INDEX_MASK} and 0 <= FIRST_TICK <= LAST_TICK");
    }
    if let Some(handle) = expected_handle {
        if handle == INVALID_ENTITY_HANDLE || entity_index(handle) != pawn {
            bail!("--pawn-handle {handle} does not identify pawn {pawn}");
        }
    }
    let mut by_tick = BTreeMap::<i32, SelectedCommand>::new();
    let mut duplicate_ticks = Vec::new();
    let mut identity = None;
    let mut previous_tick = None;
    for &command in selected {
        if command.tick < first
            || command.tick > last
            || command.handle == INVALID_ENTITY_HANDLE
            || entity_index(command.handle) != pawn
        {
            bail!("selected command has invalid pawn handle or tick: {command:?}");
        }
        if let Some(expected) = expected_handle {
            if command.handle != expected {
                bail!(
                    "pawn {pawn} tick {} has handle {}, expected {expected}",
                    command.tick,
                    command.handle
                );
            }
        }
        if let Some(previous) = previous_tick {
            if command.tick < previous {
                bail!(
                    "pawn {pawn} usercmd order regresses from tick {previous} to {}",
                    command.tick
                );
            }
        }
        previous_tick = Some(command.tick);
        match identity {
            None => identity = Some((command.handle, command.slot)),
            Some((handle, slot)) if handle != command.handle || slot != command.slot => {
                bail!(
                    "pawn {pawn} identity changes at tick {}: handle {} slot {}, expected handle {handle} slot {slot}",
                    command.tick, command.handle, command.slot
                );
            }
            _ => {}
        }
        if by_tick.insert(command.tick, command).is_some() {
            if lenient {
                duplicate_ticks.push(command.tick);
                continue;
            }
            bail!(
                "pawn {pawn} has more than one usercmd at tick {}",
                command.tick
            );
        }
    }
    let missing_ticks = (first..=last)
        .filter(|tick| !by_tick.contains_key(tick))
        .collect::<Vec<_>>();
    if !missing_ticks.is_empty() && !lenient {
        bail!("pawn {pawn} is missing usercmds at ticks {missing_ticks:?}");
    }
    let (handle, slot) = identity.context("no selected usercmds")?;
    Ok(SelectionSummary {
        handle,
        slot,
        missing_ticks,
        duplicate_ticks,
    })
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn angle_value(angle: &csgoproto::CMsgQAngle) -> Value {
    json!({"x": angle.x, "y": angle.y, "z": angle.z})
}

fn vector_value(vector: &csgoproto::CMsgVector) -> Value {
    json!({"x": vector.x, "y": vector.y, "z": vector.z})
}

fn command_value(command: &CsgoUserCmdPb) -> Value {
    let base = command.base.as_ref().expect("validated base");
    let buttons = base.buttons_pb.as_ref().map(|buttons| {
        json!({
            "buttonstate1": buttons.buttonstate1,
            "buttonstate2": buttons.buttonstate2,
            "buttonstate3": buttons.buttonstate3,
        })
    });
    let angles = base.viewangles.as_ref().map(angle_value);
    let moves = base
        .subtick_moves
        .iter()
        .map(|step| {
            json!({
                "button": step.button,
                "pressed": step.pressed,
                "when": step.when,
                "analog_forward_delta": step.analog_forward_delta,
                "analog_left_delta": step.analog_left_delta,
                "pitch_delta": step.pitch_delta,
                "yaw_delta": step.yaw_delta,
            })
        })
        .collect::<Vec<_>>();
    let history = command
        .input_history
        .iter()
        .map(|entry| {
            json!({
                "view_angles": entry.view_angles.as_ref().map(angle_value),
                "render_tick_count": entry.render_tick_count,
                "render_tick_fraction": entry.render_tick_fraction,
                "player_tick_count": entry.player_tick_count,
                "player_tick_fraction": entry.player_tick_fraction,
                "cl_interp": entry.cl_interp.as_ref().map(|value| json!({"frac": value.frac})),
                "sv_interp0": entry.sv_interp0.as_ref().map(|value| json!({
                    "src_tick": value.src_tick, "dst_tick": value.dst_tick, "frac": value.frac,
                })),
                "sv_interp1": entry.sv_interp1.as_ref().map(|value| json!({
                    "src_tick": value.src_tick, "dst_tick": value.dst_tick, "frac": value.frac,
                })),
                "player_interp": entry.player_interp.as_ref().map(|value| json!({
                    "src_tick": value.src_tick, "dst_tick": value.dst_tick, "frac": value.frac,
                })),
                "frame_number": entry.frame_number,
                "target_ent_index": entry.target_ent_index,
                "shoot_position": entry.shoot_position.as_ref().map(vector_value),
                "target_head_pos_check": entry.target_head_pos_check.as_ref().map(vector_value),
                "target_abs_pos_check": entry.target_abs_pos_check.as_ref().map(vector_value),
                "target_abs_ang_check": entry.target_abs_ang_check.as_ref().map(angle_value),
            })
        })
        .collect::<Vec<_>>();
    json!({
        "base": {
            "legacy_command_number": base.legacy_command_number,
            "client_tick": base.client_tick,
            "prediction_offset_ticks_x256": base.prediction_offset_ticks_x256,
            "pawn_entity_handle": base.pawn_entity_handle,
            "buttons": buttons,
            "viewangles": angles,
            "forwardmove": base.forwardmove,
            "leftmove": base.leftmove,
            "upmove": base.upmove,
            "impulse": base.impulse,
            "weaponselect": base.weaponselect,
            "random_seed": base.random_seed,
            "mousedx": base.mousedx,
            "mousedy": base.mousedy,
            "subtick_moves": moves,
            "move_crc_hex": base.move_crc.as_ref().map(|bytes| hex(bytes)),
            "consumed_server_angle_changes": base.consumed_server_angle_changes,
            "cmd_flags": base.cmd_flags,
            "execution_notes": base.execution_notes.as_ref().map(|notes| json!({
                "ignored_reason": notes.ignored_reason,
            })),
        },
        "input_history": history,
        "attack1_start_history_index": command.attack1_start_history_index,
        "attack2_start_history_index": command.attack2_start_history_index,
        "left_hand_desired": command.left_hand_desired,
        "is_predicting_body_shot_fx": command.is_predicting_body_shot_fx,
        "is_predicting_head_shot_fx": command.is_predicting_head_shot_fx,
        "is_predicting_kill_ragdolls": command.is_predicting_kill_ragdolls,
    })
}

fn decode(
    path: &Path,
    pawn: i32,
    first: i32,
    last: i32,
    expected_handle: Option<u32>,
    lenient: bool,
    known_protobuf: bool,
) -> Result<Value> {
    if !(0..=ENTITY_INDEX_MASK as i32).contains(&pawn) || first < 0 || first > last {
        bail!("expected pawn in 0..={ENTITY_INDEX_MASK} and 0 <= FIRST_TICK <= LAST_TICK");
    }
    let demo = std::fs::read(path).with_context(|| format!("read {}", path.display()))?;
    let index = DemoIndex::build(&demo)?;
    let mut baselines: BTreeMap<i32, CsgoUserCmdPb> = BTreeMap::new();
    let mut rows = Vec::new();
    let mut seen_ticks = BTreeSet::new();
    let mut selected = Vec::new();
    let mut decode_failures = 0usize;
    let mut unbased = 0usize;
    let mut raw_command_count = 0usize;

    for frame in &index.frames {
        if frame.cmd != CMD_PACKET && frame.cmd != CMD_SIGNON_PACKET && frame.cmd != CMD_FULL_PACKET
        {
            continue;
        }
        if frame.tick() > last {
            break;
        }
        let raw = frame.payload(&demo);
        let payload = if frame.compressed {
            snap::raw::Decoder::new().decompress_vec(raw)?
        } else {
            raw.to_vec()
        };
        let messages = if frame.cmd == CMD_FULL_PACKET {
            match CDemoFullPacket::decode(payload.as_slice())?.packet {
                Some(packet) => bitwriter::read_messages(packet.data())?,
                None => continue,
            }
        } else {
            bitwriter::read_messages(CDemoPacket::decode(payload.as_slice())?.data())?
        };
        for (message_ordinal, message) in messages.into_iter().enumerate() {
            if message.msg_type != SVC_USER_CMDS {
                continue;
            }
            let msg = CsvcMsgUserCommands::decode(message.payload.as_slice())?;
            for (message_command_index, wrapper) in msg.commands.iter().enumerate() {
                raw_command_count += 1;
                let slot = wrapper.player_slot();
                if slot < 0 {
                    continue;
                }
                let full = wrapper.data.as_ref().filter(|bytes| !bytes.is_empty());
                let delta = wrapper
                    .delta_data
                    .as_ref()
                    .filter(|bytes| !bytes.is_empty());
                let baseline_available = baselines.contains_key(&slot);
                if full.is_none() && delta.is_none() { continue; }
                let next = demo_writer::decode_recorded_usercmd(
                    baselines.get(&slot), full.map(|b| b.as_ref()), delta.map(|b| b.as_ref()));
                let Some(decoded) = next else {
                    decode_failures += 1;
                    continue;
                };
                baselines.insert(slot, decoded.clone());
                let Some(base) = decoded.base.as_ref() else {
                    unbased += 1;
                    continue;
                };
                let handle = base.pawn_entity_handle();
                let actual_pawn = entity_index(handle);
                if actual_pawn != pawn || frame.tick() < first {
                    continue;
                }
                selected.push(SelectedCommand {
                    tick: frame.tick(),
                    slot,
                    handle,
                });
                seen_ticks.insert(frame.tick());
                let mut row = json!({
                    "demo_tick": frame.tick(),
                    "frame_index": frame.index,
                    "message_ordinal": message_ordinal,
                    "message_command_index": message_command_index,
                    "player_slot": slot,
                    "pawn": actual_pawn,
                    "wrapper": {
                        "cmd_number": wrapper.cmd_number,
                        "server_tick_executed": wrapper.server_tick_executed,
                        "client_tick": wrapper.client_tick,
                    },
                    "decode": {
                        "full_data_bytes": full.map(|bytes| bytes.len()),
                        "delta_data_bytes": delta.map(|bytes| bytes.len()),
                        "baseline_available": baseline_available,
                    },
                    "usercmd": command_value(&decoded),
                });
                if known_protobuf {
                    let encoded = decoded.encode_to_vec();
                    let roundtrip = CsgoUserCmdPb::decode(encoded.as_slice())
                        .context("decode re-encoded known usercmd fields")?;
                    if roundtrip != decoded {
                        bail!("known usercmd protobuf round trip differs");
                    }
                    use std::fmt::Write as _;
                    let mut encoded_hex = String::with_capacity(encoded.len() * 2);
                    for byte in encoded {
                        write!(&mut encoded_hex, "{byte:02x}").expect("write to string");
                    }
                    row["reencoded_known_protobuf_hex"] = Value::String(encoded_hex);
                }
                rows.push(row);
            }
        }
    }
    let selection =
        validate_selection_mode(&selected, pawn, first, last, expected_handle, lenient)?;
    let event_json = demo_writer::inspect_restore_entity_events(&demo)?;
    let events: Vec<EntityEvent> = serde_json::from_str(&event_json)?;
    let lifecycle = validate_lifecycle(&events, pawn, first, last, selection.handle)?;
    // Keep rows in command order. The validation above proves that this order
    // covers exactly one command per tick, with one full pawn handle and slot.
    Ok(json!({
        "source": path,
        "pawn": pawn,
        "pawn_handle": selection.handle,
        "pawn_serial": selection.handle >> 14,
        "player_slot": selection.slot,
        "identity_proof": {
            "source": "svc_PacketEntities create/delete lifecycle",
            "entity_index_bits": 14,
            "create_tick": lifecycle.create_tick,
            "latest_checkpoint_tick": lifecycle.checkpoint_tick,
            "class_id": lifecycle.class_id,
            "class_name": "CCSPlayerPawn",
            "serial": lifecycle.serial,
        },
        "first": first,
        "last": last,
        "raw_commands_seen_before_or_within_window": raw_command_count,
        "decode_failures_before_or_within_window": decode_failures,
        "unbased_commands_before_or_within_window": unbased,
        "selected_command_count": rows.len(),
        "selected_tick_count": seen_ticks.len(),
        "missing_ticks": selection.missing_ticks,
        "duplicate_ticks": selection.duplicate_ticks,
        "lenient": lenient,
        "commands": rows,
    }))
}

pub(crate) fn main() -> Result<()> {
    let mut args = std::env::args().collect::<Vec<_>>();
    let lenient = args.iter().any(|arg| arg == "--lenient");
    let known_protobuf = args.iter().any(|arg| arg == "--known-protobuf");
    args.retain(|arg| arg != "--lenient" && arg != "--known-protobuf");
    if args.len() != 5 && args.len() != 7 {
        bail!("usage: export_usercmd_window DEMO PAWN FIRST_TICK LAST_TICK [--pawn-handle HANDLE] [--lenient] [--known-protobuf]");
    }
    let expected_handle = if args.len() == 7 {
        if args[5] != "--pawn-handle" {
            bail!("expected --pawn-handle HANDLE");
        }
        let value = args[6]
            .strip_prefix("0x")
            .or_else(|| args[6].strip_prefix("0X"));
        Some(match value {
            Some(hex) => u32::from_str_radix(hex, 16).context("hex pawn handle")?,
            None => args[6].parse().context("decimal pawn handle")?,
        })
    } else {
        None
    };
    let pawn = args[2].parse().context("pawn index")?;
    let first = args[3].parse().context("first tick")?;
    let last = args[4].parse().context("last tick")?;
    let result = decode(
        Path::new(&args[1]),
        pawn,
        first,
        last,
        expected_handle,
        lenient,
        known_protobuf,
    )?;
    println!("{}", serde_json::to_string_pretty(&result)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn command(tick: i32, slot: i32, handle: u32) -> SelectedCommand {
        SelectedCommand { tick, slot, handle }
    }

    fn event(tick: i32, kind: &str, serial: u32, checkpoint: bool) -> EntityEvent {
        EntityEvent {
            tick,
            entity: 152,
            class_id: 41,
            class_name: "CCSPlayerPawn".into(),
            serial,
            kind: kind.into(),
            checkpoint,
        }
    }

    #[test]
    fn validates_contiguous_full_handle_and_slot() {
        let handle = (51 << 14) | 4096;
        let rows = [command(10, 7, handle), command(11, 7, handle)];
        assert_eq!(entity_index(handle), 4096);
        assert_eq!(
            validate_selection(&rows, 4096, 10, 11, Some(handle)).unwrap(),
            SelectionSummary {
                handle,
                slot: 7,
                missing_ticks: vec![],
                duplicate_ticks: vec![]
            }
        );
    }

    #[test]
    fn lenient_mode_reports_gap_and_duplicate() {
        let handle = (51 << 14) | 152;
        let rows = [
            command(10, 7, handle),
            command(10, 7, handle),
            command(12, 7, handle),
        ];
        assert!(validate_selection(&rows, 152, 10, 12, None).is_err());
        let summary = validate_selection_mode(&rows, 152, 10, 12, None, true).unwrap();
        assert_eq!(summary.duplicate_ticks, vec![10]);
        assert_eq!(summary.missing_ticks, vec![11]);
    }

    #[test]
    fn rejects_gap_and_duplicate() {
        let handle = (51 << 14) | 152;
        assert!(
            validate_selection(&[command(10, 7, handle)], 152, 10, 11, None)
                .unwrap_err()
                .to_string()
                .contains("missing usercmds")
        );
        assert!(validate_selection(
            &[command(10, 7, handle), command(10, 7, handle)],
            152,
            10,
            10,
            None
        )
        .unwrap_err()
        .to_string()
        .contains("more than one"));
    }

    #[test]
    fn rejects_serial_and_slot_change() {
        let first = (51 << 14) | 152;
        let second = (52 << 14) | 152;
        assert!(validate_selection(
            &[command(10, 7, first), command(11, 7, second)],
            152,
            10,
            11,
            None
        )
        .unwrap_err()
        .to_string()
        .contains("identity changes"));
        assert!(validate_selection(
            &[command(10, 7, first), command(11, 8, first)],
            152,
            10,
            11,
            None
        )
        .unwrap_err()
        .to_string()
        .contains("identity changes"));
        assert!(
            validate_selection(&[command(10, 7, first)], 152, 10, 10, Some(second))
                .unwrap_err()
                .to_string()
                .contains("expected")
        );
    }

    #[test]
    fn rejects_invalid_and_out_of_order_rows() {
        let handle = (51 << 14) | 152;
        assert!(
            validate_selection(&[command(10, 7, INVALID_ENTITY_HANDLE)], 152, 10, 10, None)
                .is_err()
        );
        assert!(validate_selection(
            &[command(11, 7, handle), command(10, 7, handle)],
            152,
            10,
            11,
            None
        )
        .unwrap_err()
        .to_string()
        .contains("order regresses"));
    }

    #[test]
    fn proves_serial_against_packet_create_and_checkpoint() {
        let rows = [
            event(0, "create", 101, false),
            event(3841, "create", 101, true),
        ];
        let handle = (101 << 14) | 152;
        assert_eq!(
            validate_lifecycle(&rows, 152, 5180, 5214, handle).unwrap(),
            LifecycleProof {
                create_tick: 0,
                checkpoint_tick: Some(3841),
                serial: 101,
                class_id: 41
            }
        );
        assert!(
            validate_lifecycle(&rows, 152, 5180, 5214, (102 << 14) | 152)
                .unwrap_err()
                .to_string()
                .contains("packet creation")
        );
    }

    #[test]
    fn rejects_lifecycle_gap_and_reuse() {
        let handle = (101 << 14) | 152;
        let late = [event(11, "create", 101, false)];
        assert!(validate_lifecycle(&late, 152, 10, 12, handle).is_err());
        let deleted = [
            event(0, "create", 101, false),
            event(11, "delete", 101, false),
        ];
        assert!(validate_lifecycle(&deleted, 152, 10, 12, handle).is_err());
        let reused = [
            event(0, "create", 101, false),
            event(11, "create", 102, false),
        ];
        assert!(validate_lifecycle(&reused, 152, 10, 12, handle).is_err());
    }
}

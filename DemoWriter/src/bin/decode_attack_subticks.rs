//! Read-only exact press/release decoder for recorded attack or jump commands.

#[path = "../bitwriter.rs"]
mod bitwriter;
#[path = "../frame.rs"]
mod frame;
#[path = "../index.rs"]
mod index;

use anyhow::{Context, Result};
use csgoproto::{
    CDemoFullPacket, CDemoPacket, CMsgTeFireBullets, CsgoUserCmdPb, CsvcMsgUserCommands,
};
use frame::{CMD_FULL_PACKET, CMD_PACKET, CMD_SIGNON_PACKET};
use index::DemoIndex;
use prost::Message;
use serde_json::json;
use std::collections::BTreeMap;
use std::path::Path;

const SVC_USER_CMDS: u32 = 76;
const GE_FIRE_BULLETS: u32 = 452;
const IN_ATTACK: u64 = 1;
const IN_JUMP: u64 = 2;

fn decode(
    path: &Path,
    pawn: i32,
    first: i32,
    last: i32,
    button: &str,
    mask: u64,
) -> Result<serde_json::Value> {
    let demo = std::fs::read(path)?;
    let index = DemoIndex::build(&demo)?;
    let mut baselines: BTreeMap<i32, CsgoUserCmdPb> = BTreeMap::new();
    let mut rows = Vec::new();
    let mut discharges = Vec::new();
    let mut failed_delta = 0;
    let mut unbased = 0;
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
        for message in messages {
            if message.msg_type == GE_FIRE_BULLETS && frame.cmd != CMD_FULL_PACKET {
                if let Ok(shot) = CMsgTeFireBullets::decode(message.payload.as_slice()) {
                    let shooter = (shot.player() & 0x7ff) as i32;
                    if (pawn < 0 || shooter == pawn) && frame.tick() >= first {
                        discharges.push(json!({"demo_tick": frame.tick(), "pawn": shooter,
                                               "player_handle": shot.player(),
                                               "weapon_id": shot.weapon_id(),
                                               "item_def_index": shot.item_def_index(),
                                               "frame_index": frame.index}));
                    }
                }
            }
            if message.msg_type != SVC_USER_CMDS {
                continue;
            }
            let Ok(msg) = CsvcMsgUserCommands::decode(message.payload.as_slice()) else {
                continue;
            };
            for command in &msg.commands {
                let slot = command.player_slot();
                if slot < 0 {
                    continue;
                }
                let full = command.data.as_ref().filter(|data| !data.is_empty());
                let delta = command.delta_data.as_ref().filter(|data| !data.is_empty());
                let mut next = if let Some(data) = full {
                    CsgoUserCmdPb::decode(data.as_ref()).ok()
                } else if delta.is_some() {
                    baselines.get(&slot).cloned()
                } else {
                    continue;
                };
                if let Some(data) = delta {
                    next = next.as_ref().and_then(|base| {
                        parser::second_pass::usercmd_delta::apply_delta(base, data.as_ref())
                    });
                }
                let Some(decoded) = next else {
                    failed_delta += 1;
                    continue;
                };
                baselines.insert(slot, decoded.clone());
                let Some(base) = decoded.base.as_ref() else {
                    unbased += 1;
                    continue;
                };
                let actual_pawn = (base.pawn_entity_handle() & 0x7ff) as i32;
                if (pawn >= 0 && actual_pawn != pawn) || frame.tick() < first {
                    continue;
                }
                let held = base
                    .buttons_pb
                    .as_ref()
                    .is_some_and(|b| b.buttonstate1() & mask != 0);
                let steps = base
                    .subtick_moves
                    .iter()
                    .filter(|s| s.button() & mask != 0)
                    .map(|s| {
                        json!({"pressed": s.pressed, "when": s.when,
                                    "button": s.button(),
                                    "analog_forward_delta": s.analog_forward_delta,
                                    "analog_left_delta": s.analog_left_delta,
                                    "pitch_delta": s.pitch_delta,
                                    "yaw_delta": s.yaw_delta})
                    })
                    .collect::<Vec<_>>();
                let mut row = json!({"demo_tick": frame.tick(), "slot": slot,
                                     "pawn": actual_pawn, "client_tick": base.client_tick,
                                     "command_number": base.legacy_command_number,
                                     "button_held": held, "button_steps": steps});
                if button == "attack" {
                    row["attack_held"] = json!(held);
                    row["attack_steps"] = row["button_steps"].clone();
                }
                rows.push(row);
            }
        }
    }
    Ok(
        json!({"source": path, "pawn": pawn, "first": first, "last": last,
              "button": button, "button_mask": mask,
              "failed_delta_commands_before_or_within_window": failed_delta,
              "unbased_commands_before_or_within_window": unbased,
              "commands": rows, "discharges": discharges}),
    )
}

fn main() -> Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    if args.len() != 5 && args.len() != 6 {
        anyhow::bail!("usage: decode_attack_subticks DEMO PAWN FIRST LAST [attack|jump]");
    }
    let pawn = args[2].parse().context("pawn index")?;
    let first = args[3].parse().context("first tick")?;
    let last = args[4].parse().context("last tick")?;
    let button = args.get(5).map(String::as_str).unwrap_or("attack");
    let mask = match button {
        "attack" => IN_ATTACK,
        "jump" => IN_JUMP,
        _ => anyhow::bail!("button must be attack or jump"),
    };
    let result = decode(Path::new(&args[1]), pawn, first, last, button, mask)?;
    println!("{}", serde_json::to_string_pretty(&result)?);
    Ok(())
}

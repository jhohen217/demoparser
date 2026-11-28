//! Decoder for `CMsgServerUserCmd.delta_data` payloads emitted by CS2's
//! `codegen_delta_encoder`.
//!
//! Singular fields retain protobuf wire encoding except for wire type 7,
//! which resets a field to its declared default. The repeated input-history
//! and subtick fields resize and partially update the previous list in current
//! CS2 demos. Unknown or malformed operations fail the whole delta so callers
//! can keep the previous per-player baseline unchanged.

use csgoproto::CBaseUserCmdExecutionNotes;
use csgoproto::CInButtonStatePb;
use csgoproto::CMsgQAngle;
use csgoproto::CsgoUserCmdPb;
use prost::Message;
use std::collections::BTreeMap;

#[derive(Clone, PartialEq, Message)]
struct DeltaBaseUserCmdPb {
    #[prost(int32, optional, tag = "1")]
    legacy_command_number: Option<i32>,
    #[prost(int32, optional, tag = "2")]
    client_tick: Option<i32>,
    #[prost(uint32, optional, tag = "17")]
    prediction_offset_ticks_x256: Option<u32>,
    #[prost(message, optional, tag = "3")]
    buttons_pb: Option<CInButtonStatePb>,
    #[prost(message, optional, tag = "4")]
    viewangles: Option<CMsgQAngle>,
    #[prost(float, optional, tag = "5")]
    forwardmove: Option<f32>,
    #[prost(float, optional, tag = "6")]
    leftmove: Option<f32>,
    #[prost(float, optional, tag = "7")]
    upmove: Option<f32>,
    #[prost(int32, optional, tag = "8")]
    impulse: Option<i32>,
    #[prost(int32, optional, tag = "9")]
    weaponselect: Option<i32>,
    #[prost(int32, optional, tag = "10")]
    random_seed: Option<i32>,
    #[prost(int32, optional, tag = "11")]
    mousedx: Option<i32>,
    #[prost(int32, optional, tag = "12")]
    mousedy: Option<i32>,
    #[prost(uint32, optional, tag = "14")]
    pawn_entity_handle: Option<u32>,
    #[prost(bytes = "bytes", repeated, tag = "18")]
    subtick_moves_delta: Vec<prost::bytes::Bytes>,
    #[prost(bytes = "bytes", optional, tag = "19")]
    move_crc: Option<prost::bytes::Bytes>,
    #[prost(uint32, optional, tag = "20")]
    consumed_server_angle_changes: Option<u32>,
    #[prost(int32, optional, tag = "21")]
    cmd_flags: Option<i32>,
    #[prost(bytes = "bytes", optional, tag = "22")]
    execution_notes: Option<prost::bytes::Bytes>,
}

#[derive(Clone, PartialEq, Message)]
struct DeltaCsgoUserCmdPb {
    #[prost(message, optional, tag = "1")]
    base: Option<DeltaBaseUserCmdPb>,
    #[prost(bytes = "bytes", repeated, tag = "2")]
    input_history_delta: Vec<prost::bytes::Bytes>,
    #[prost(int32, optional, tag = "6")]
    attack1_start_history_index: Option<i32>,
    #[prost(int32, optional, tag = "7")]
    attack2_start_history_index: Option<i32>,
    #[prost(bool, optional, tag = "9")]
    left_hand_desired: Option<bool>,
    #[prost(bool, optional, tag = "11")]
    is_predicting_body_shot_fx: Option<bool>,
    #[prost(bool, optional, tag = "12")]
    is_predicting_head_shot_fx: Option<bool>,
    #[prost(bool, optional, tag = "13")]
    is_predicting_kill_ragdolls: Option<bool>,
}

fn read_varint(bytes: &mut &[u8]) -> Option<u64> {
    let mut value = 0_u64;
    for shift in (0..70).step_by(7) {
        let (&byte, rest) = bytes.split_first()?;
        *bytes = rest;
        value |= u64::from(byte & 0x7f) << shift;
        if byte & 0x80 == 0 {
            return Some(value);
        }
    }
    None
}

fn write_varint(mut value: u64, out: &mut Vec<u8>) {
    while value >= 0x80 {
        out.push((value as u8 & 0x7f) | 0x80);
        value >>= 7;
    }
    out.push(value as u8);
}

#[derive(Clone, Copy)]
enum MessageSchema {
    CsgoUserCmd,
    BaseUserCmd,
    Buttons,
    QAngle,
    InputHistory,
    SubtickMove,
    Interpolation,
    InterpolationCl,
}

impl MessageSchema {
    fn field_wire_type(self, field: u64) -> Option<u8> {
        match self {
            Self::CsgoUserCmd => match field {
                1 | 2 => Some(2),
                6 | 7 | 9 | 11 | 12 | 13 => Some(0),
                _ => None,
            },
            Self::BaseUserCmd => match field {
                1 | 2 | 8 | 9 | 10 | 11 | 12 | 14 | 17 | 20 | 21 => Some(0),
                3 | 4 | 18 | 19 | 22 => Some(2),
                5 | 6 | 7 => Some(5),
                _ => None,
            },
            Self::Buttons => match field {
                1..=3 => Some(0),
                _ => None,
            },
            Self::QAngle => match field {
                1..=3 => Some(5),
                _ => None,
            },
            Self::InputHistory => match field {
                2 | 12..=15 | 66..=69 => Some(2),
                4 | 6 | 64 | 65 => Some(0),
                5 | 7 => Some(5),
                _ => None,
            },
            Self::Interpolation => match field {
                1 | 2 => Some(0),
                3 => Some(5),
                _ => None,
            },
            Self::InterpolationCl => match field {
                3 => Some(5),
                _ => None,
            },
            Self::SubtickMove => match field {
                1 | 2 => Some(0),
                3 | 4 | 5 | 8 | 9 => Some(5),
                _ => None,
            },
        }
    }

    fn child(self, field: u64) -> Option<Self> {
        match (self, field) {
            (Self::CsgoUserCmd, 1) => Some(Self::BaseUserCmd),
            (Self::BaseUserCmd, 3) => Some(Self::Buttons),
            (Self::BaseUserCmd, 4) => Some(Self::QAngle),
            (Self::InputHistory, 12) => Some(Self::InterpolationCl),
            (Self::InputHistory, 13..=15) => Some(Self::Interpolation),
            (Self::InputHistory, 2 | 66..=69) => Some(Self::QAngle),
            _ => None,
        }
    }

    fn reset_fields(self) -> &'static [(u64, u8)] {
        match self {
            Self::CsgoUserCmd => &[(1, 2), (2, 2), (6, 0), (7, 0), (9, 0), (11, 0), (12, 0), (13, 0)],
            Self::BaseUserCmd => &[
                (1, 0),
                (2, 0),
                (17, 0),
                (3, 2),
                (4, 2),
                (5, 5),
                (6, 5),
                (7, 5),
                (8, 0),
                (9, 0),
                (10, 0),
                (11, 0),
                (12, 0),
                (14, 0),
                (18, 2),
                (19, 2),
                (20, 0),
                (21, 0),
                (22, 2),
            ],
            Self::Buttons => &[(1, 0), (2, 0), (3, 0)],
            Self::QAngle => &[(1, 5), (2, 5), (3, 5)],
            Self::InputHistory => &[
                (2, 2),
                (4, 0),
                (5, 5),
                (6, 0),
                (7, 5),
                (12, 2),
                (13, 2),
                (14, 2),
                (15, 2),
                (66, 2),
                (67, 2),
                (68, 2),
                (69, 2),
                (64, 0),
                (65, 0),
            ],
            Self::Interpolation => &[(1, 0), (2, 0), (3, 5)],
            Self::InterpolationCl => &[(3, 5)],
            Self::SubtickMove => &[(1, 0), (2, 0), (3, 5), (4, 5), (5, 5), (8, 5), (9, 5)],
        }
    }

    fn write_default(self, field: u64, wire_type: u8, out: &mut Vec<u8>) -> Option<()> {
        match wire_type {
            0 => {
                let value = match (self, field) {
                    (Self::CsgoUserCmd, 6 | 7) | (Self::InputHistory, 65) | (Self::Interpolation, 1 | 2) => u64::MAX,
                    (Self::BaseUserCmd, 14) => 0x00ff_ffff,
                    _ => 0,
                };
                write_varint(value, out);
            }
            1 => out.extend_from_slice(&[0; 8]),
            2 => {
                let nested = match self.child(field) {
                    Some(child) => child.explicit_defaults()?,
                    None => Vec::new(),
                };
                write_varint(nested.len() as u64, out);
                out.extend_from_slice(&nested);
            }
            5 => out.extend_from_slice(&[0; 4]),
            _ => return None,
        }
        Some(())
    }

    fn explicit_defaults(self) -> Option<Vec<u8>> {
        let mut out = Vec::new();
        for &(field, wire_type) in self.reset_fields() {
            write_varint((field << 3) | u64::from(wire_type), &mut out);
            self.write_default(field, wire_type, &mut out)?;
        }
        Some(out)
    }
}

fn sanitize_message(mut bytes: &[u8], schema: MessageSchema) -> Option<Vec<u8>> {
    let mut out = Vec::with_capacity(bytes.len());
    while !bytes.is_empty() {
        let key = read_varint(&mut bytes)?;
        let field = key >> 3;
        let wire_type = (key & 0x07) as u8;
        if field == 0 {
            return None;
        }

        if wire_type == 7 {
            let normal_wire_type = schema.field_wire_type(field)?;
            write_varint((field << 3) | u64::from(normal_wire_type), &mut out);
            schema.write_default(field, normal_wire_type, &mut out)?;
            continue;
        }

        write_varint(key, &mut out);
        match wire_type {
            0 => {
                let value = read_varint(&mut bytes)?;
                write_varint(value, &mut out);
            }
            1 => {
                let (value, rest) = bytes.split_at_checked(8)?;
                out.extend_from_slice(value);
                bytes = rest;
            }
            2 => {
                let length = usize::try_from(read_varint(&mut bytes)?).ok()?;
                let (value, rest) = bytes.split_at_checked(length)?;
                let value = if let Some(child) = schema.child(field) {
                    sanitize_message(value, child)?
                } else {
                    value.to_vec()
                };
                write_varint(value.len() as u64, &mut out);
                out.extend_from_slice(&value);
                bytes = rest;
            }
            5 => {
                let (value, rest) = bytes.split_at_checked(4)?;
                out.extend_from_slice(value);
                bytes = rest;
            }
            _ => return None,
        }
    }
    Some(out)
}

fn decode_repeated<M>(payloads: &[prost::bytes::Bytes], schema: MessageSchema, baseline: &[M]) -> Option<Vec<M>>
where
    M: Message + Default + Clone,
{
    let mut messages = baseline.to_vec();
    for payload in payloads {
        let mut bytes = payload.as_ref();
        if bytes.is_empty() {
            messages.clear();
            continue;
        }
        while !bytes.is_empty() {
            let key = read_varint(&mut bytes)?;
            let index = usize::try_from(key >> 3).ok()?;
            if index > 4096 {
                return None;
            }
            if key & 7 == 7 {
                messages.resize_with(index, M::default);
                continue;
            }
            if key & 7 != 2 {
                return None;
            }
            if index > messages.len() {
                return None;
            }
            if index == messages.len() {
                messages.push(M::default());
            }
            let length = usize::try_from(read_varint(&mut bytes)?).ok()?;
            let (message, rest) = bytes.split_at_checked(length)?;
            let message = sanitize_message(message, schema)?;
            messages[index].merge(message.as_slice()).ok()?;
            bytes = rest;
        }
    }
    Some(messages)
}

fn replace_if_some<T>(target: &mut Option<T>, value: Option<T>) {
    if let Some(value) = value {
        *target = Some(value);
    }
}

fn merge_buttons(target: &mut Option<CInButtonStatePb>, delta: CInButtonStatePb) {
    let target = target.get_or_insert_with(|| Default::default());
    replace_if_some(&mut target.buttonstate1, delta.buttonstate1);
    replace_if_some(&mut target.buttonstate2, delta.buttonstate2);
    replace_if_some(&mut target.buttonstate3, delta.buttonstate3);
}

fn merge_qangle(target: &mut Option<CMsgQAngle>, delta: CMsgQAngle) {
    let target = target.get_or_insert_with(|| Default::default());
    replace_if_some(&mut target.x, delta.x);
    replace_if_some(&mut target.y, delta.y);
    replace_if_some(&mut target.z, delta.z);
}

#[derive(PartialEq, Eq)]
struct FullField<'a> {
    encoded: &'a [u8],
    body: &'a [u8],
}

fn full_fields(mut bytes: &[u8], schema: MessageSchema) -> Option<BTreeMap<u64, Vec<FullField<'_>>>> {
    let mut fields = BTreeMap::<_, Vec<_>>::new();
    while !bytes.is_empty() {
        let start = bytes;
        let key = read_varint(&mut bytes)?;
        let tag = key >> 3;
        let kind = (key & 7) as u8;
        if schema.field_wire_type(tag)? != kind {
            return None;
        }
        let body = match kind {
            0 => {
                let start = bytes;
                read_varint(&mut bytes)?;
                &start[..start.len() - bytes.len()]
            }
            2 | 5 => {
                let len = if kind == 2 { usize::try_from(read_varint(&mut bytes)?).ok()? } else { 4 };
                let (body, rest) = bytes.split_at_checked(len)?;
                bytes = rest;
                body
            }
            _ => return None,
        };
        fields.entry(tag).or_default().push(FullField {
            encoded: &start[..start.len() - bytes.len()],
            body,
        });
    }
    Some(fields)
}

fn write_message(tag: u64, body: &[u8], out: &mut Vec<u8>) {
    write_varint((tag << 3) | 2, out);
    write_varint(body.len() as u64, out);
    out.extend_from_slice(body);
}

fn encode_list(old: &[FullField<'_>], new: &[FullField<'_>], schema: MessageSchema) -> Option<Vec<u8>> {
    if new.len() > 4096 {
        return None;
    }
    let mut delta = Vec::new();
    if old.len() != new.len() {
        write_varint(((new.len() as u64) << 3) | 7, &mut delta);
    }
    for (index, next) in new.iter().enumerate() {
        let previous = old.get(index).map_or(&[][..], |row| row.body);
        let child = encode_fields(previous, next.body, schema)?;
        if !child.is_empty() {
            write_message(index as u64, &child, &mut delta);
        }
    }
    Some(delta)
}

fn encode_fields(old: &[u8], new: &[u8], schema: MessageSchema) -> Option<Vec<u8>> {
    let old = full_fields(old, schema)?;
    let new = full_fields(new, schema)?;
    let mut out = Vec::new();
    for &(tag, kind) in schema.reset_fields() {
        let prior = old.get(&tag).map(Vec::as_slice).unwrap_or_default();
        let next = new.get(&tag).map(Vec::as_slice).unwrap_or_default();
        if prior == next {
            continue;
        }
        let list = match (schema, tag) {
            (MessageSchema::CsgoUserCmd, 2) => Some(MessageSchema::InputHistory),
            (MessageSchema::BaseUserCmd, 18) => Some(MessageSchema::SubtickMove),
            _ => None,
        };
        if let Some(child) = list {
            if next.is_empty() {
                write_varint((tag << 3) | 7, &mut out);
            } else {
                write_message(tag, &encode_list(prior, next, child)?, &mut out);
            }
            continue;
        }
        // The reset opcode installs an explicit default. Preserving an absent
        // scalar field in the target requires a full command.
        let [next] = next else { return None };
        if prior.len() > 1 {
            return None;
        }
        // Stock writes literal defaults when introducing a field. Use the
        // reset opcode only for transitions observed on existing fields.
        let can_reset = !prior.is_empty()
            && matches!(
                (schema, tag),
                (MessageSchema::CsgoUserCmd, 6 | 7)
                    | (MessageSchema::BaseUserCmd, 4 | 9 | 20 | 22)
                    | (MessageSchema::Buttons, 2)
                    | (MessageSchema::InputHistory, 12..=15)
            );
        let mut reset = Vec::new();
        if can_reset {
            write_varint((tag << 3) | u64::from(kind), &mut reset);
            schema.write_default(tag, kind, &mut reset)?;
        }
        if can_reset && next.encoded == reset {
            write_varint((tag << 3) | 7, &mut out);
        } else if let Some(child) = schema.child(tag) {
            let prior = prior.first().map_or(&[][..], |row| row.body);
            write_message(tag, &encode_fields(prior, next.body, child)?, &mut out);
        } else if matches!((schema, tag), (MessageSchema::BaseUserCmd, 11 | 12)) {
            // The native delta reader requires a 32-bit varint for mouse
            // deltas, including negative values. Full protobufs may use ten bytes.
            let mut value = next.body;
            let bits = read_varint(&mut value)? as u32;
            write_varint(tag << 3, &mut out);
            write_varint(u64::from(bits), &mut out);
        } else {
            out.extend_from_slice(next.encoded);
        }
    }
    Some(out)
}

/// Encode a delta only when the decoder reconstructs the exact full command.
/// A caller can keep the next full command as the baseline on refusal.
pub fn encode_exact_delta(baseline: &CsgoUserCmdPb, next: &CsgoUserCmdPb) -> Option<Vec<u8>> {
    let wanted = next.encode_to_vec();
    let mut delta = encode_fields(&baseline.encode_to_vec(), &wanted, MessageSchema::CsgoUserCmd)?;
    if delta.is_empty() {
        next.base.as_ref()?;
        write_message(1, &[], &mut delta);
    }
    (apply_delta(baseline, &delta)?.encode_to_vec() == wanted).then_some(delta)
}

/// Apply a complete command delta, preserving omitted list and nested fields.
pub fn apply_delta(baseline: &CsgoUserCmdPb, delta_data: &[u8]) -> Option<CsgoUserCmdPb> {
    let sanitized = sanitize_message(delta_data, MessageSchema::CsgoUserCmd)?;
    let delta = DeltaCsgoUserCmdPb::decode(sanitized.as_slice()).ok()?;
    let mut next = baseline.clone();

    if !delta.input_history_delta.is_empty() {
        next.input_history = decode_repeated(&delta.input_history_delta, MessageSchema::InputHistory, &next.input_history)?;
    }
    replace_if_some(&mut next.attack1_start_history_index, delta.attack1_start_history_index);
    replace_if_some(&mut next.attack2_start_history_index, delta.attack2_start_history_index);
    replace_if_some(&mut next.left_hand_desired, delta.left_hand_desired);
    replace_if_some(&mut next.is_predicting_body_shot_fx, delta.is_predicting_body_shot_fx);
    replace_if_some(&mut next.is_predicting_head_shot_fx, delta.is_predicting_head_shot_fx);
    replace_if_some(&mut next.is_predicting_kill_ragdolls, delta.is_predicting_kill_ragdolls);

    if let Some(delta_base) = delta.base {
        let base = next.base.get_or_insert(Default::default());
        replace_if_some(&mut base.legacy_command_number, delta_base.legacy_command_number);
        replace_if_some(&mut base.client_tick, delta_base.client_tick);
        replace_if_some(&mut base.prediction_offset_ticks_x256, delta_base.prediction_offset_ticks_x256);
        if let Some(buttons) = delta_base.buttons_pb {
            merge_buttons(&mut base.buttons_pb, buttons);
        }
        if let Some(viewangles) = delta_base.viewangles {
            merge_qangle(&mut base.viewangles, viewangles);
        }
        replace_if_some(&mut base.forwardmove, delta_base.forwardmove);
        replace_if_some(&mut base.leftmove, delta_base.leftmove);
        replace_if_some(&mut base.upmove, delta_base.upmove);
        replace_if_some(&mut base.impulse, delta_base.impulse);
        replace_if_some(&mut base.weaponselect, delta_base.weaponselect);
        replace_if_some(&mut base.random_seed, delta_base.random_seed);
        replace_if_some(&mut base.mousedx, delta_base.mousedx);
        replace_if_some(&mut base.mousedy, delta_base.mousedy);
        replace_if_some(&mut base.pawn_entity_handle, delta_base.pawn_entity_handle);
        replace_if_some(&mut base.move_crc, delta_base.move_crc);
        replace_if_some(&mut base.consumed_server_angle_changes, delta_base.consumed_server_angle_changes);
        replace_if_some(&mut base.cmd_flags, delta_base.cmd_flags);
        if let Some(notes) = delta_base.execution_notes {
            base.execution_notes = Some(CBaseUserCmdExecutionNotes::decode(notes).ok()?);
        }
        if !delta_base.subtick_moves_delta.is_empty() {
            base.subtick_moves = decode_repeated(&delta_base.subtick_moves_delta, MessageSchema::SubtickMove, &base.subtick_moves)?;
        }
    }

    Some(next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use csgoproto::{CBaseUserCmdPb, CsgoInputHistoryEntryPb, CSubtickMoveStep};

    #[test]
    fn encode_exact_delta_roundtrips_mixed_input() {
        let mut next = CsgoUserCmdPb {
            base: Some(CBaseUserCmdPb {
                client_tick: Some(101),
                buttons_pb: Some(CInButtonStatePb { buttonstate1: Some(1), ..Default::default() }),
                viewangles: Some(CMsgQAngle { x: Some(-0.0), ..Default::default() }),
                subtick_moves: vec![CSubtickMoveStep { when: Some(0.25), ..Default::default() }],
                ..Default::default()
            }),
            input_history: vec![CsgoInputHistoryEntryPb { player_tick_count: Some(101), ..Default::default() }],
            ..Default::default()
        };
        let before = next.clone();
        next.input_history.push(CsgoInputHistoryEntryPb { player_tick_count: Some(102), ..Default::default() });
        let base = next.base.as_mut().unwrap();
        base.viewangles.as_mut().unwrap().x = Some(0.0);
        base.buttons_pb.as_mut().unwrap().buttonstate1 = Some(0);
        base.subtick_moves.clear();
        let delta = encode_exact_delta(&before, &next).unwrap();
        assert_eq!(apply_delta(&before, &delta).unwrap().encode_to_vec(), next.encode_to_vec());
    }

    #[test]
    fn encode_exact_delta_uses_stock_field_order_and_reset_opcodes() {
        let before = CsgoUserCmdPb {
            base: Some(CBaseUserCmdPb {
                client_tick: Some(100),
                weaponselect: Some(44),
                subtick_moves: vec![CSubtickMoveStep { when: Some(0.25), ..Default::default() }],
                ..Default::default()
            }),
            attack1_start_history_index: Some(1),
            ..Default::default()
        };
        let mut next = before.clone();
        let base = next.base.as_mut().unwrap();
        base.client_tick = Some(101);
        base.prediction_offset_ticks_x256 = Some(0);
        base.weaponselect = Some(0);
        base.subtick_moves.clear();
        next.attack1_start_history_index = Some(-1);
        assert_eq!(
            encode_exact_delta(&before, &next),
            Some(vec![0x0a, 0x08, 0x10, 0x65, 0x88, 0x01, 0x00, 0x4f, 0x97, 0x01, 0x37])
        );
    }

    #[test]
    fn encode_exact_delta_uses_32_bit_varints_for_negative_mouse_input() {
        let before = CsgoUserCmdPb { base: Some(Default::default()), ..Default::default() };
        let mut next = before.clone();
        let base = next.base.as_mut().unwrap();
        base.mousedx = Some(-5);
        base.mousedy = Some(i32::MIN);
        let delta = encode_exact_delta(&before, &next).unwrap();
        assert_eq!(delta, [0x0a, 0x0c, 0x58, 0xfb, 0xff, 0xff, 0xff, 0x0f, 0x60, 0x80, 0x80, 0x80, 0x80, 0x08]);
        assert_eq!(apply_delta(&before, &delta), Some(next));
    }

    #[test]
    fn encode_exact_delta_refuses_materializing_an_absent_field() {
        let before = CsgoUserCmdPb { attack1_start_history_index: Some(-1), ..Default::default() };
        assert!(encode_exact_delta(&before, &CsgoUserCmdPb::default()).is_none());
    }

    #[test]
    fn input_presence_merge_distinguishes_missing_inherited_and_explicit_zero() {
        let mut unknown = None;
        merge_buttons(&mut unknown, CInButtonStatePb::default());
        assert_eq!(unknown.as_ref().unwrap().buttonstate1, None);
        let mut known = Some(CInButtonStatePb { buttonstate1: Some(1), ..Default::default() });
        merge_buttons(&mut known, CInButtonStatePb::default());
        assert_eq!(known.as_ref().unwrap().buttonstate1, Some(1));
        merge_buttons(&mut known, CInButtonStatePb { buttonstate1: Some(0), ..Default::default() });
        assert_eq!(known.as_ref().unwrap().buttonstate1, Some(0));
        merge_buttons(&mut known, CInButtonStatePb::default());
        assert_eq!(known.as_ref().unwrap().buttonstate1, Some(0));
    }


    #[test]
    fn merges_july_usercmd_fields_and_repeated_subticks() {
        let bytes = [
            0x0a, 0x40, 0x10, 0xa5, 0x54, 0x1a, 0x06, 0x08, 0x90, 0x08, 0x10, 0x80, 0x08, 0x22, 0x0a, 0x0d, 0x87, 0x85, 0x29, 0x40, 0x15, 0x36, 0x07, 0xc7,
            0x42, 0x35, 0x00, 0x00, 0x80, 0xbf, 0x50, 0xf8, 0xfb, 0xa7, 0xf7, 0x07, 0x58, 0x51, 0x60, 0x06, 0x92, 0x01, 0x17, 0x0f, 0x02, 0x14, 0x08, 0x80,
            0x08, 0x10, 0x01, 0x1d, 0x00, 0x00, 0xd8, 0x3e, 0x45, 0x3c, 0x4e, 0x11, 0xbf, 0x4d, 0xf0, 0x6a, 0xd5, 0x40,
        ];
        let mut baseline = CsgoUserCmdPb::default();
        baseline.base = Some(Default::default());
        baseline.base.as_mut().unwrap().forwardmove = Some(0.75);
        baseline.base.as_mut().unwrap().viewangles = Some(CMsgQAngle {
            z: Some(17.0),
            ..Default::default()
        });

        let command = apply_delta(&baseline, &bytes).unwrap();
        let base = command.base.unwrap();
        let buttons = base.buttons_pb.unwrap();
        assert_eq!(buttons.buttonstate1, Some(0x410));
        assert_eq!(buttons.buttonstate2, Some(0x400));
        assert_eq!(base.forwardmove, Some(0.75));
        assert_eq!(base.leftmove, Some(-1.0));
        assert_eq!(base.viewangles.unwrap().z, Some(17.0));
        assert_eq!(base.subtick_moves.len(), 1);
        assert_eq!(base.subtick_moves[0].button(), 0x400);
        assert!(base.subtick_moves[0].pressed());
        assert!((base.subtick_moves[0].when() - 0.421875).abs() < f32::EPSILON);
    }

    #[test]
    fn partial_history_update_preserves_prior_fields_and_resizes() {
        let mut baseline = CsgoUserCmdPb::default();
        baseline.input_history = vec![csgoproto::CsgoInputHistoryEntryPb {
            render_tick_count: Some(100),
            player_tick_count: Some(105),
            ..Default::default()
        }];
        // Resize to two, update only entry zero's render tick, append entry one.
        let next = apply_delta(&baseline, &[0x12, 0x08, 0x17, 0x02, 0x02, 0x20, 0x65, 0x0a, 0x00, 0x00]);
        assert!(next.is_none()); // Trailing malformed operation fails the whole delta.
        let next = apply_delta(&baseline, &[0x12, 0x07, 0x17, 0x02, 0x02, 0x20, 0x65, 0x0a, 0x00]).unwrap();
        assert_eq!(next.input_history.len(), 2);
        assert_eq!(next.input_history[0].render_tick_count(), 101);
        assert_eq!(next.input_history[0].player_tick_count(), 105);
        assert_eq!(baseline.input_history.len(), 1);
        let cleared = apply_delta(&next, &[0x17]).unwrap();
        assert!(cleared.input_history.is_empty());
    }

    #[test]
    fn reset_nested_interpolation_restores_declared_defaults() {
        let mut baseline = CsgoUserCmdPb::default();
        baseline.input_history = vec![csgoproto::CsgoInputHistoryEntryPb {
            sv_interp0: Some(csgoproto::CsgoInterpolationInfoPb {
                src_tick: Some(120),
                dst_tick: Some(121),
                frac: Some(0.5),
            }),
            ..Default::default()
        }];
        let next = apply_delta(&baseline, &[0x12, 0x03, 0x02, 0x01, 0x6f]).unwrap();
        let interp = next.input_history[0].sv_interp0.as_ref().unwrap();
        assert_eq!(interp.src_tick(), -1);
        assert_eq!(interp.dst_tick(), -1);
        assert_eq!(interp.frac(), 0.0);
    }

    #[test]
    fn rejects_missing_repeated_entry_without_mutating_baseline() {
        let baseline = CsgoUserCmdPb::default();
        let delta = [0x12, 0x02, 0x0a, 0x00];
        assert!(apply_delta(&baseline, &delta).is_none());
        assert_eq!(baseline, CsgoUserCmdPb::default());
    }

    #[test]
    fn expands_nested_clear_markers_and_preserves_omitted_fields() {
        let bytes = [
            0x0a, 0x12, 0x10, 0xa6, 0x54, 0x1a, 0x01, 0x17, 0x50, 0xed, 0xf1, 0xc9, 0xdd, 0x03, 0x97, 0x01, 0xa8, 0x01, 0x80, 0x01,
        ];
        let mut baseline = CsgoUserCmdPb::default();
        let mut base = csgoproto::CBaseUserCmdPb::default();
        base.forwardmove = Some(1.0);
        base.buttons_pb = Some(CInButtonStatePb {
            buttonstate1: Some(1),
            buttonstate2: Some(2),
            buttonstate3: Some(3),
        });
        baseline.base = Some(base);

        let command = apply_delta(&baseline, &bytes).unwrap();
        let base = command.base.unwrap();
        assert_eq!(base.forwardmove, Some(1.0));
        let buttons = base.buttons_pb.unwrap();
        assert_eq!(buttons.buttonstate1, Some(1));
        assert_eq!(buttons.buttonstate2, Some(0));
        assert_eq!(buttons.buttonstate3, Some(3));
    }

    #[test]
    fn wire_seven_uses_declared_nonzero_defaults() {
        let mut baseline = CsgoUserCmdPb::default();
        baseline.attack1_start_history_index = Some(4);
        baseline.base = Some(csgoproto::CBaseUserCmdPb {
            pawn_entity_handle: Some(123),
            ..Default::default()
        });

        let command = apply_delta(&baseline, &[0x37, 0x0a, 0x01, 0x77]).unwrap();
        assert_eq!(command.attack1_start_history_index, Some(-1));
        assert_eq!(command.base.unwrap().pawn_entity_handle, Some(0x00ff_ffff));
    }
}

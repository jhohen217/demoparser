//! Compact observed-positive minima; snapshots never reset original chronology.
use crate::boundary::{
    filter_ordered_entries_for_class, scan_ordered_entity_lifecycle_and_packets, OrderedEntry,
};
use crate::{bitwriter, frame::*, index::DemoIndex, recorded_usercmd::decode_recorded_usercmd};
use ahash::{AHashMap, AHashSet};
use anyhow::{bail, ensure, Context, Result};
use csgoproto::{CDemoFullPacket, CDemoPacket, CnetMsgTick, CsgoUserCmdPb, CsvcMsgUserCommands};
use prost::Message;
use serde_json::{json, Value};
use std::collections::BTreeMap;

#[derive(Clone, Debug)]
pub(crate) struct FastCommandMinimaWitness {
    pub(crate) packet: i32,
    pub(crate) entity: i32,
    pub(crate) class_id: u32,
    pub(crate) serial: u32,
    pub(crate) full_wire14: u32,
    pub(crate) positive_semantics_qualified: bool,
    pub(crate) checkpoint_baseline_dependent: bool,
}

#[derive(Clone, Debug)]
pub(crate) struct FoldedUserCmdScan {
    pub(crate) generation_count: usize,
    pub(crate) decode_failures: u64,
    pub(crate) qualified_witnesses: Vec<FastCommandMinimaWitness>,
}

#[derive(Clone, Debug)]
pub(crate) struct FastStage5SourceScan {
    pub(crate) generation_count: usize,
    pub(crate) decode_failures: u64,
    pub(crate) qualified_witnesses: Vec<FastCommandMinimaWitness>,
    pub(crate) src_net_ticks: AHashMap<i32, i32>,
    pub(crate) src_ambiguous_positions: AHashSet<(u32, i32)>,
    pub(crate) src_pawn_rows: Vec<OrderedEntry>,
}

/// Shared incremental tracker for non-checkpoint entity handles and `CsvcMsgUserCommands`
/// witness discovery, usable by both standalone `inspect_recorded_command_minima_fast`
/// and the unified Stage 2-6 receiver scan.
pub(crate) struct UserCmdMinimaTracker {
    active: AHashMap<u32, (u32, u32)>,
    identities: AHashMap<i32, (u32, u32)>,
    invalid: AHashSet<i32>,
    baselines: AHashMap<i32, CsgoUserCmdPb>,
    checkpoint_basis: AHashMap<i32, bool>,
    generation_witness: AHashMap<u32, Option<FastCommandMinimaWitness>>,
    decode_failures: u64,
}

impl UserCmdMinimaTracker {
    pub(crate) fn new() -> Self {
        Self {
            active: AHashMap::new(),
            identities: AHashMap::new(),
            invalid: AHashSet::new(),
            baselines: AHashMap::new(),
            checkpoint_basis: AHashMap::new(),
            generation_witness: AHashMap::new(),
            decode_failures: 0,
        }
    }

    pub(crate) fn apply_raw_lifecycle(
        &mut self,
        entity: i32,
        command: u32,
        class_id: Option<u32>,
        serial: Option<u32>,
        checkpoint: bool,
    ) -> Result<()> {
        if checkpoint {
            return Ok(());
        }
        if command == 2 {
            let cid = class_id.context("create class absent")?;
            let ser = serial.context("create serial absent")?;
            ensure!(ser < (1 << 17), "actual17bit create serial");
            self.identities.insert(entity, (cid, ser));
            self.invalid.remove(&entity);
            let handle = (ser << 14) | (entity as u32);
            self.active.insert(entity as u32, (handle, cid));
            return Ok(());
        }
        let mut identity_conflict = false;
        if !self.invalid.contains(&entity) {
            if let (Some(&expected), Some(c), Some(s)) = (self.identities.get(&entity), class_id, serial) {
                if expected != (c, s) {
                    identity_conflict = true;
                    self.invalid.insert(entity);
                    self.identities.remove(&entity);
                }
            }
        }
        if identity_conflict {
            self.active.remove(&(entity as u32));
        } else if command == 3 && !self.invalid.contains(&entity) {
            if let Some((_cid, ser)) = self.identities.remove(&entity) {
                let expected_handle = (ser << 14) | (entity as u32);
                if self.active.get(&(entity as u32)).map(|(h, _)| *h) == Some(expected_handle) {
                    self.active.remove(&(entity as u32));
                }
            }
        }
        Ok(())
    }

    /// Decode one `CsvcMsgUserCommands` payload and return newly qualified `(entity, class_id, serial, packet)`
    /// witnesses observed on this message.
    pub(crate) fn ingest_user_commands(
        &mut self,
        payload: &[u8],
        frame_tick: i32,
        is_checkpoint: bool,
        fail_on_decode_error: bool,
    ) -> Result<Vec<(i32, u32, u32, i32)>> {
        let msg = CsvcMsgUserCommands::decode(payload)?;
        let mut new_witnesses = Vec::new();
        for wrapper in &msg.commands {
            let slot = wrapper.player_slot();
            if slot < 0 {
                continue;
            }
            let full = wrapper.data.as_ref().filter(|x| !x.is_empty()).map(|x| x.as_ref());
            let delta = wrapper.delta_data.as_ref().filter(|x| !x.is_empty()).map(|x| x.as_ref());
            if full.is_none() && delta.is_none() {
                continue;
            }
            let Some((command, checkpoint_dependent)) = next_command_fast(
                &mut self.baselines,
                &mut self.checkpoint_basis,
                is_checkpoint,
                slot,
                full,
                delta,
            ) else {
                self.decode_failures += 1;
                if fail_on_decode_error {
                    bail!("no qualified command minima witnesses");
                }
                continue;
            };
            let Some(base) = command.base.as_ref() else {
                continue;
            };
            let handle = base.pawn_entity_handle();
            let entity = handle & 0x3fff;
            if entity == 0 || handle == 0x00ff_ffff || handle >> 14 >= (1 << 17) {
                continue;
            }
            if is_checkpoint {
                continue;
            }
            let joined = self
                .active
                .get(&entity)
                .filter(|(h, _)| *h == handle)
                .map(|(_, class)| *class);
            let qualified = joined.is_some() && !checkpoint_dependent;
            if !self.generation_witness.contains_key(&handle) {
                ensure!(
                    self.generation_witness.len() < 32768,
                    "bounded command generation count"
                );
            }
            let slot_opt = self.generation_witness.entry(handle).or_insert(None);
            if qualified && slot_opt.is_none() {
                let class_id = joined.unwrap();
                let serial = handle >> 14;
                *slot_opt = Some(FastCommandMinimaWitness {
                    packet: frame_tick,
                    entity: entity as i32,
                    class_id,
                    serial,
                    full_wire14: handle,
                    positive_semantics_qualified: true,
                    checkpoint_baseline_dependent: false,
                });
                new_witnesses.push((entity as i32, class_id, serial, frame_tick));
            }
        }
        Ok(new_witnesses)
    }

    pub(crate) fn finish(self) -> FoldedUserCmdScan {
        let generation_count = self.generation_witness.len();
        let qualified_witnesses = self.generation_witness.into_values().flatten().collect();
        FoldedUserCmdScan {
            generation_count,
            decode_failures: self.decode_failures,
            qualified_witnesses,
        }
    }
}

pub(crate) fn next_command_fast(
    baselines: &mut AHashMap<i32, CsgoUserCmdPb>,
    checkpoint_basis: &mut AHashMap<i32, bool>,
    checkpoint: bool,
    slot: i32,
    full: Option<&[u8]>,
    delta: Option<&[u8]>,
) -> Option<(CsgoUserCmdPb, bool)> {
    let command = decode_recorded_usercmd(baselines.get(&slot), full, delta)?;
    let dependent = if full.is_some() {
        checkpoint
    } else {
        checkpoint || checkpoint_basis.get(&slot).copied().unwrap_or(false)
    };
    baselines.insert(slot, command.clone());
    checkpoint_basis.insert(slot, dependent);
    Some((command, dependent))
}

/// Fast mathematical pre-check for Stage 5: every qualified ordinary witness `p` requires
/// `CMD_PACKET` at tick `p` carrying non-empty `CsvcMsgUserCommands` (`msg_type == 76`)
/// AND matching `src_net_tick(p) == rec_net_tick(p)` plus `src_net_tick(p + 1) == rec_net_tick(p + 1)`
/// whenever present in `src`. Runs without `BoundaryBuilder` or entity decoding (<5 ms).
#[cfg(all(test, feature = "fixture-tests"))]
pub(crate) fn has_possible_stage5_witness(
    demo: &[u8],
    idx: &DemoIndex,
    rec_net_ticks: &AHashMap<i32, i32>,
) -> Result<bool> {
    let mut src_net_ticks = AHashMap::<i32, i32>::new();
    let mut usercmd_ticks = Vec::<i32>::new();
    let mut decoder = snap::raw::Decoder::new();
    for frame in &idx.frames {
        if frame.cmd != CMD_PACKET {
            continue;
        }
        let raw = frame.payload(demo);
        let decoded_buf;
        let payload = if frame.compressed {
            decoded_buf = decoder.decompress_vec(raw)?;
            decoded_buf.as_slice()
        } else {
            raw
        };
        let packet = CDemoPacket::decode(payload)?;
        let data = packet.data();
        if data.is_empty() {
            continue;
        }
        let messages = bitwriter::read_messages(data)?;
        let ft = frame.tick();
        let mut has_usercmd = false;
        for message in &messages {
            if message.msg_type == 4 {
                if let Ok(t) = CnetMsgTick::decode(message.payload.as_slice()) {
                    if let Some(val) = t.tick {
                        src_net_ticks.insert(ft, val as i32);
                    }
                }
            } else if message.msg_type == 76 && !has_usercmd {
                let msg = CsvcMsgUserCommands::decode(message.payload.as_slice())?;
                if msg.commands.iter().any(|w| {
                    w.player_slot() >= 0
                        && (w.data.as_ref().is_some_and(|d| !d.is_empty())
                            || w.delta_data.as_ref().is_some_and(|d| !d.is_empty()))
                }) {
                    has_usercmd = true;
                }
            }
        }
        if has_usercmd {
            usercmd_ticks.push(ft);
        }
    }
    for p in usercmd_ticks {
        let p_ok = match (src_net_ticks.get(&p), rec_net_ticks.get(&p)) {
            (Some(s), Some(r)) => s == r,
            _ => false,
        };
        if !p_ok {
            continue;
        }
        let next_ok = match (src_net_ticks.get(&(p + 1)), rec_net_ticks.get(&(p + 1))) {
            (Some(s), Some(r)) => s == r,
            _ => false,
        };
        if next_ok {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Single-pass native source scan for Stage 5: fuses entity lifecycle, usercmd minima,
/// packet clock verification (with immediate bail on parity mismatch), and pawn slot filter.
pub(crate) fn inspect_recorded_command_minima_fast(
    demo: &[u8],
    rec_net_ticks: Option<&AHashMap<i32, i32>>,
    expected_actors: Option<&AHashSet<(i32, u32, u32)>>,
) -> Result<FastStage5SourceScan> {
    if expected_actors.is_some_and(|a| a.is_empty()) {
        bail!("no qualified command minima witnesses");
    }
    let idx = DemoIndex::build(demo)?;
    let mut tracker = UserCmdMinimaTracker::new();
    let mut src_net_ticks = AHashMap::<i32, i32>::new();
    let mut seen_frame_positions = AHashSet::<(u32, i32)>::new();
    let mut src_ambiguous_positions = AHashSet::<(u32, i32)>::new();
    for f in &idx.frames {
        if f.cmd == CMD_PACKET || f.cmd == CMD_FULL_PACKET {
            let key = (f.cmd, f.tick());
            if !seen_frame_positions.insert(key) {
                src_ambiguous_positions.insert(key);
            }
        }
    }
    let mut needed_clock_ticks = AHashSet::<i32>::new();
    let mut pending_clock_ticks = Vec::<i32>::new();
    let mut last_packet_tick: Option<i32> = None;

    let check_clock_at = |t: i32, nt: i32, expected: &AHashMap<i32, i32>| -> Result<()> {
        if expected.get(&t).copied() != Some(nt) {
            bail!("original and converted packet clocks differ at publication");
        }
        Ok(())
    };

    let entries = scan_ordered_entity_lifecycle_and_packets(
        demo,
        &idx,
        |_frame_ordinal, frame, _message_ordinal, message, new_entries| {
            for e in new_entries {
                tracker.apply_raw_lifecycle(
                    e.entity,
                    e.raw_command,
                    e.class_id,
                    e.serial,
                    e.checkpoint,
                )?;
            }
            if frame.cmd == CMD_PACKET {
                let ft = frame.tick();
                if last_packet_tick.is_some_and(|prev| ft > prev) && !pending_clock_ticks.is_empty() {
                    if let Some(expected) = rec_net_ticks {
                        let mut i = 0usize;
                        while i < pending_clock_ticks.len() {
                            let ct = pending_clock_ticks[i];
                            if ct < ft {
                                match (src_net_ticks.get(&ct).copied(), expected.get(&ct).copied()) {
                                    (Some(s), Some(r)) if s == r => {
                                        pending_clock_ticks.swap_remove(i);
                                        continue;
                                    }
                                    _ => bail!("original and converted packet clocks differ at publication"),
                                }
                            }
                            i += 1;
                        }
                    }
                }
                last_packet_tick = Some(ft);
            }
            if frame.cmd == CMD_PACKET && message.msg_type == 4 {
                if let Ok(t) = CnetMsgTick::decode(message.payload.as_slice()) {
                    if let Some(val) = t.tick {
                        let nt = val as i32;
                        let ft = frame.tick();
                        src_net_ticks.insert(ft, nt);
                        if let Some(expected) = rec_net_ticks {
                            if needed_clock_ticks.contains(&ft) {
                                check_clock_at(ft, nt, expected)?;
                            }
                        }
                    }
                }
                return Ok(());
            }
            if message.msg_type != 76 {
                return Ok(());
            }
            let is_checkpoint = frame.cmd == CMD_FULL_PACKET;
            let new_witnesses = tracker.ingest_user_commands(
                message.payload.as_slice(),
                frame.tick(),
                is_checkpoint,
                expected_actors.is_some(),
            )?;
            if let Some(expected) = rec_net_ticks {
                for (entity, class_id, serial, packet) in new_witnesses {
                    let track = expected_actors
                        .is_none_or(|actors| actors.contains(&(entity, class_id, serial)));
                    if track {
                        for ct in [packet, packet + 1] {
                            let Some(&exp_nt) = expected.get(&ct) else {
                                bail!("original and converted packet clocks differ at publication");
                            };
                            if needed_clock_ticks.insert(ct) {
                                if let Some(&nt) = src_net_ticks.get(&ct) {
                                    if nt != exp_nt {
                                        bail!("original and converted packet clocks differ at publication");
                                    }
                                } else {
                                    pending_clock_ticks.push(ct);
                                }
                            }
                        }
                    }
                }
            }
            Ok(())
        },
    )?;

    let folded = tracker.finish();
    let src_pawn_rows = filter_ordered_entries_for_class(entries, "CCSPlayerPawn");
    Ok(FastStage5SourceScan {
        generation_count: folded.generation_count,
        decode_failures: folded.decode_failures,
        qualified_witnesses: folded.qualified_witnesses,
        src_net_ticks,
        src_ambiguous_positions,
        src_pawn_rows,
    })
}

fn next_command(baselines:&mut BTreeMap<i32,CsgoUserCmdPb>,checkpoint_basis:&mut BTreeMap<i32,bool>,
    checkpoint:bool,slot:i32,full:Option<&[u8]>,delta:Option<&[u8]>)->Option<(CsgoUserCmdPb,bool)> {
    // Same single physical per-slot baseline as the legacy exporter. Only the
    // provenance bit is separate; it is not an alternate command decoder.
    let command=decode_recorded_usercmd(baselines.get(&slot),full,delta)?;
    let dependent=if full.is_some(){checkpoint}else{checkpoint||checkpoint_basis.get(&slot).copied().unwrap_or(false)};
    baselines.insert(slot,command.clone());checkpoint_basis.insert(slot,dependent);Some((command,dependent))
}

pub(crate) fn apply_original_lifecycle(e:&Value,active:&mut BTreeMap<u32,(u32,u32)>)->Result<()> {
    if e["checkpoint"]==false {
        let entity=e["entity"].as_u64().context("entity index")? as u32;
        if e["identity_conflict"]==true {
            active.remove(&entity); // Explicit invalidation to Unknown, NOT a lifetime-delete assertion.
            return Ok(());
        }
        let joined=e["chronological_full_wire14"].as_u64().map(|h|h as u32);
        match e["raw_command"].as_u64(){
            Some(2)=>{if let (Some(handle),Some(class))=(joined,e["chronological_class_id"].as_u64()){
                active.insert(entity,(handle,class as u32));}},
            Some(3)=>{if joined.is_some()&&active.get(&entity).map(|(h,_)|*h)==joined{active.remove(&entity);}},
            _=>{}
        }
    }
    Ok(())
}

fn generation_join(active:&BTreeMap<u32,(u32,u32)>,handle:u32)->Option<u32> {
    active.get(&(handle&0x3fff)).filter(|(h,_)|*h==handle).map(|(_,class)|*class)
}

/// Uses the exact shared legacy command decoder; no full PB/raw field output.
pub fn inspect_recorded_command_minima(demo:&[u8])->Result<String> {
    let idx=DemoIndex::build(demo)?;
    let lifecycle=crate::boundary::ordered_entity_lifecycle_data(demo,&idx)?;
    let events=lifecycle["entries"].as_array().context("ordered lifecycle entries")?;
    let mut at=0;let mut active=BTreeMap::<u32,(u32,u32)>::new();
    let mut baselines=BTreeMap::<i32,CsgoUserCmdPb>::new();
    let mut checkpoint_basis=BTreeMap::<i32,bool>::new();
    let mut minima=BTreeMap::<u32,Value>::new();
    let(mut wrappers,mut failures,mut unbased,mut snapshot_commands)=(0u64,0u64,0u64,0u64);
    for (frame_ordinal,frame)in idx.frames.iter().enumerate() {
        if !matches!(frame.cmd,CMD_PACKET|CMD_SIGNON_PACKET|CMD_FULL_PACKET){continue;}
        let raw=if frame.compressed{snap::raw::Decoder::new().decompress_vec(frame.payload(demo))?}
            else{frame.payload(demo).to_vec()};
        let packet=if frame.cmd==CMD_FULL_PACKET {
            match CDemoFullPacket::decode(raw.as_slice())?.packet{Some(p)=>p,None=>continue}
        }else{CDemoPacket::decode(raw.as_slice())?};
        for(message_ordinal,message)in bitwriter::read_messages(packet.data())?.into_iter().enumerate(){
            // Apply only original noncheckpoint lifecycle events that physically
            // precede this message. Snapshot identity remains a separate branch.
            while at<events.len(){
                let e=&events[at];
                let position=(e["frame_ordinal"].as_u64().context("event frame")?,e["message_ordinal"].as_u64().context("event message")?);
                if position>=(frame_ordinal as u64,message_ordinal as u64){break;}
                apply_original_lifecycle(e,&mut active)?;
                at+=1;
            }
            if message.msg_type!=76{continue;}
            let msg=CsvcMsgUserCommands::decode(message.payload.as_slice())?;
            for(command_ordinal,wrapper)in msg.commands.iter().enumerate(){
                wrappers+=1;let slot=wrapper.player_slot();if slot<0{continue;}
                let full=wrapper.data.as_ref().filter(|x|!x.is_empty()).map(|x|x.as_ref());
                let delta=wrapper.delta_data.as_ref().filter(|x|!x.is_empty()).map(|x|x.as_ref());
                if full.is_none()&&delta.is_none(){continue;}
                let Some((command,checkpoint_dependent))=next_command(&mut baselines,&mut checkpoint_basis,
                    frame.cmd==CMD_FULL_PACKET,slot,full,delta)else{failures+=1;continue;};
                let Some(base)=command.base.as_ref()else{unbased+=1;continue;};
                let handle=base.pawn_entity_handle();let entity=handle&0x3fff;
                if entity==0||handle==0x00ff_ffff||handle>>14>=(1<<17){unbased+=1;continue;}
                if frame.cmd==CMD_FULL_PACKET{snapshot_commands+=1;continue;}
                ensure!(minima.len()<32768,"bounded command generation count");
                let joined=generation_join(&active,handle);
                let qualified=joined.is_some()&&!checkpoint_dependent;
                let witness=json!({"Packet":frame.tick(),"frame_ordinal":frame_ordinal,
                    "frame_offset":frame.frame_offset,"message_ordinal":message_ordinal,
                    "command_ordinal":command_ordinal,"player_slot":slot,
                    "wrapper_cmd_number":wrapper.cmd_number,
                    "wrapper_server_tick_executed":wrapper.server_tick_executed,
                    "wrapper_client_tick":wrapper.client_tick,
                    "full_wire14":handle,"entity":entity,"serial":handle>>14,
                    "class_id":joined,"checkpoint_baseline_dependent":checkpoint_dependent,
                    "positive_semantics_qualified":qualified,
                    "original_spawn_state":if joined.is_some(){"ObservedOriginalCreate"}else{"Unknown"},
                    "ordinary_generation_join":if joined.is_some(){"ObservedMatchingOriginalCreate"}else{"Unknown"}});
                let row=minima.entry(handle).or_insert_with(||json!({"first_observed_positive":witness.clone(),"first_qualified_ordinary_witness":null,
                    "observed_positive_count":0u64,"initial_ever_state":"Unknown","whole_lifetime_first_qualified":false}));
                let count=row["observed_positive_count"].as_u64().unwrap();row["observed_positive_count"]=json!(count+1);
                if qualified&&row["first_qualified_ordinary_witness"].is_null(){row["first_qualified_ordinary_witness"]=witness;}
            }
        }
    }
    let result=json!({"schema":"recorded-command-observed-minima-DATA.v1","generations":minima.values().collect::<Vec<_>>(),
        "wrapper_count":wrappers,"decode_failures":failures,"unbased_or_invalid":unbased,
        "snapshot_commands_not_original_positive":snapshot_commands,
        "identity_conflict_events":events.iter().filter(|e|e["identity_conflict"]==true).count(),
        "decoder_baseline_policy":"Actual legacy single physical per-slot baseline plus explicit checkpoint dependency",
        "earliest_observed_not_proved_first":true,"initial_ever_state":"Unknown","native_qualified":false});
    let text=serde_json::to_string(&result)?;ensure!(text.len()<=8*1024*1024,"bounded command minima JSON");Ok(text)
}

#[cfg(test)] mod tests {
    use super::*;
    fn full(handle:u32,left:bool)->Vec<u8> {
        // Actual protobuf: CsgoUserCmdPb.base(1), pawn_entity_handle(14),
        // plus left_hand_desired(9). Decode with the production PB decoder.
        let mut value=handle;let mut base=vec![0x70];
        while value>=128{base.push((value as u8&0x7f)|0x80);value>>=7;}base.push(value as u8);
        let mut bytes=vec![0x0a,base.len()as u8];bytes.extend(base);bytes.extend([0x48,u8::from(left)]);bytes
    }
    fn event(command:u32,handle:u32,checkpoint:bool)->Value {
        json!({"entity":handle&0x3fff,"full_wire14":handle,"class_id":41,
            "raw_command":command,"checkpoint":checkpoint,"identity_conflict":false,
            "chronological_full_wire14":if checkpoint{None}else{Some(handle)},
            "chronological_class_id":if checkpoint{None}else{Some(41)}})
    }
    #[test] fn ordered_lifecycle_minima_checkpoint_baseline_matches_legacy_with_dependency() {
        let(mut slots,mut basis)=(BTreeMap::new(),BTreeMap::new());
        let a=(914<<14)|213;let b=(915<<14)|213;
        let (initial,dep)=next_command(&mut slots,&mut basis,false,3,Some(&full(a,false)),None).unwrap();
        assert!(!dep);
        let (snapshot,dep)=next_command(&mut slots,&mut basis,true,3,Some(&full(b,true)),None).unwrap();assert!(dep);
        let expected=decode_recorded_usercmd(Some(&snapshot),None,Some(&[0x48,0x00])).unwrap();
        let (ordinary,dep)=next_command(&mut slots,&mut basis,false,3,None,Some(&[0x48,0x00])).unwrap();
        assert_eq!(ordinary.encode_to_vec(),expected.encode_to_vec());assert!(dep);
        assert_eq!(ordinary.base.unwrap().pawn_entity_handle(),b);
        // Fresh ordinary full+delta is an ordinary anchor, removing dependency.
        let (fresh,dep)=next_command(&mut slots,&mut basis,false,3,Some(&full(a,false)),Some(&[0x48,0x01])).unwrap();
        assert!(!dep);assert_eq!(fresh.base.unwrap().pawn_entity_handle(),a);
        // Ordinary full -> snapshot delta also uses the SAME decoder baseline.
        let expected=decode_recorded_usercmd(Some(&initial),None,Some(&[0x48,0x01])).unwrap();
        next_command(&mut slots,&mut basis,false,4,Some(&full(a,false)),None).unwrap();
        let (snapshot,dep)=next_command(&mut slots,&mut basis,true,4,None,Some(&[0x48,0x01])).unwrap();
        assert_eq!(snapshot.encode_to_vec(),expected.encode_to_vec());assert!(dep);
    }
    #[test] fn ordered_lifecycle_minima_checkpoint_identity_does_not_reset_original_join() {
        let mut ledger=BTreeMap::new();let a=(914<<14)|213;let b=(915<<14)|213;
        // Initial FullPacket snapshot is not an original create. A subsequent
        // genuine positive still proves which full14 it addressed, with spawn
        // Unknown; it is not rejected or promoted to initial false.
        apply_original_lifecycle(&event(2,a,true),&mut ledger).unwrap();
        let positive=decode_recorded_usercmd(None,Some(&full(a,false)),None).unwrap();
        let addressed=positive.base.unwrap().pawn_entity_handle();
        assert_eq!(addressed,a);assert_eq!(generation_join(&ledger,addressed),None);
        apply_original_lifecycle(&event(2,a,false),&mut ledger).unwrap();
        apply_original_lifecycle(&event(2,b,true),&mut ledger).unwrap();
        let command=decode_recorded_usercmd(None,Some(&full(a,false)),None).unwrap();
        assert_eq!(generation_join(&ledger,command.base.unwrap().pawn_entity_handle()),Some(41));
        assert_eq!(generation_join(&ledger,b),None);
    }
    #[test] fn ordered_lifecycle_minima_pvs_preserves_join_but_delete_and_reuse_do_not() {
        let mut ledger=BTreeMap::new();let a=(914<<14)|213;let b=(915<<14)|213;
        let handle=|h|decode_recorded_usercmd(None,Some(&full(h,false)),None).unwrap().base.unwrap().pawn_entity_handle();
        apply_original_lifecycle(&event(2,a,false),&mut ledger).unwrap();
        apply_original_lifecycle(&event(1,a,false),&mut ledger).unwrap();
        assert_eq!(generation_join(&ledger,handle(a)),Some(41));
        apply_original_lifecycle(&event(3,a,false),&mut ledger).unwrap();
        assert_eq!(generation_join(&ledger,handle(a)),None);
        apply_original_lifecycle(&event(2,b,false),&mut ledger).unwrap();
        assert_eq!(generation_join(&ledger,handle(a)),None);assert_eq!(generation_join(&ledger,handle(b)),Some(41));
    }

    #[cfg(feature = "fixture-tests")]
    #[test]
    fn stage5_fast_precheck_rejects_missing_or_mismatched_clocks() {
        let base = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let demo_path = [
            base.join("../src/demoparser_rust/src/parser/test_demo.dem"),
            base.join("../src/parser/test_demo.dem"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .expect("test_demo.dem present in workspace");
        let demo = std::fs::read(&demo_path).unwrap();
        let idx = DemoIndex::build(&demo).unwrap();
        let empty = AHashMap::new();
        assert!(!has_possible_stage5_witness(&demo, &idx, &empty).unwrap());
        let err_empty_actors =
            inspect_recorded_command_minima_fast(&demo, Some(&empty), Some(&AHashSet::new()))
                .unwrap_err();
        assert!(err_empty_actors
            .to_string()
            .contains("no qualified command minima witnesses"));
        let res_no_match = inspect_recorded_command_minima_fast(&demo, Some(&empty), None);
        if let Ok(scan) = res_no_match {
            assert!(scan.qualified_witnesses.is_empty());
        } else {
            let msg = res_no_match.unwrap_err().to_string();
            assert!(msg.contains("original and converted packet clocks differ at publication"));
        }
    }
}

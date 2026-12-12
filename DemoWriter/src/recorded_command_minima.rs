//! Compact observed-positive minima; snapshots never reset original chronology.
use crate::{bitwriter, frame::*, index::DemoIndex, recorded_usercmd::decode_recorded_usercmd};
use anyhow::{ensure, Context, Result};
use csgoproto::{CDemoFullPacket, CDemoPacket, CsgoUserCmdPb, CsvcMsgUserCommands};
use prost::Message;
use serde_json::{json, Value};
use std::collections::BTreeMap;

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
}

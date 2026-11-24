//! Additive ordered wire lifecycle DATA; no guessed initial ever-state.
use super::*;
use serde::Serialize;

pub(super) struct RawEntry {
    pub entity: i32,
    pub command: u32,
    pub entry_ordinal: i32,
    pub class_id: Option<u32>,
    pub serial: Option<u32>,
}

#[derive(Clone, Debug, Serialize)]
struct OrderedEntry {
    frame_ordinal: usize,
    frame_offset: u64,
    frame_command: u32,
    message_ordinal: usize,
    entry_ordinal: i32,
    tick: i32,
    entity: i32,
    raw_command: u32,
    kind: &'static str,
    checkpoint: bool,
    class_id: Option<u32>,
    serial: Option<u32>,
    full_wire14: Option<u32>,
    identity_source: &'static str,
    raw_decoder_class_id: Option<u32>,
    raw_decoder_class_name: Option<String>,
    raw_decoder_serial: Option<u32>,
    legacy_event_emitted: bool,
    chronological_class_id: Option<u32>,
    chronological_serial: Option<u32>,
    chronological_full_wire14: Option<u32>,
    chronology_state: &'static str,
    identity_conflict: bool,
}

fn kind(command: u32) -> Result<&'static str> {
    match command {
        1 => Ok("pvs_leave"),
        2 => Ok("create_or_reenter"),
        3 => Ok("delete"),
        _ => anyhow::bail!("not a lifecycle command"),
    }
}

fn resolve(entries: &mut [OrderedEntry]) -> Result<()> {
    let mut identities = BTreeMap::<i32, (u32, u32)>::new();
    let mut invalid = BTreeSet::new();
    let mut previous = None;
    for e in entries {
        let order = (e.frame_ordinal, e.message_ordinal, e.entry_ordinal);
        ensure!(previous.is_none_or(|p| p < order), "non-strict physical lifecycle order");
        previous = Some(order);
        // Raw fields remain EXACT decoder observations for legacy projection.
        e.raw_decoder_class_id=e.class_id; e.raw_decoder_serial=e.serial;
        e.legacy_event_emitted=e.raw_command==2 || e.class_id.is_some();
        e.full_wire14 = e.serial.filter(|s|*s<(1<<17)).filter(|_|(0..16384).contains(&e.entity))
            .map(|s|(s<<14)|e.entity as u32);
        if e.checkpoint { e.chronology_state="SnapshotOnly"; continue; }
        if e.raw_command==2 {
            let pair=(e.class_id.context("create class absent")?,e.serial.context("create serial absent")?);
            ensure!(pair.1<(1<<17),"actual17bit create serial");
            identities.insert(e.entity,pair);invalid.remove(&e.entity);
        } else if !invalid.contains(&e.entity) {
            if let (Some(&expected),Some(class),Some(serial))=(identities.get(&e.entity),e.class_id,e.serial) {
                if expected!=(class,serial) {
                    e.identity_conflict=true;invalid.insert(e.entity);identities.remove(&e.entity);
                }
            }
        }
        if invalid.contains(&e.entity) { e.chronology_state="UnknownAfterIdentityConflict"; }
        else if let Some(&(class,serial))=identities.get(&e.entity) {
            e.chronological_class_id=Some(class);e.chronological_serial=Some(serial);
            e.chronological_full_wire14=Some((serial<<14)|e.entity as u32);
            e.chronology_state="ObservedOriginalCreate";
        }
        if e.raw_command==3 && !invalid.contains(&e.entity) {identities.remove(&e.entity);}
    }
    Ok(())
}

fn scan_ordered_entity_lifecycle(demo: &[u8], idx: &index::DemoIndex) -> Result<Vec<OrderedEntry>> {
    let builder = BoundaryBuilder::new(demo, idx)?;
    let mut state = State {
        classes: &builder.classes, qf: &builder.qf, huf: &builder.huf,
        entities: BTreeMap::new(), baselines: BTreeMap::new(),
        baseline_entries: Vec::new(), alternate_baselines: BTreeMap::new(),
        non_transmitted: BTreeSet::new(), template: None,
    };
    let mut entries = Vec::new();
    let mut legacy = Vec::new();
    let mut no_fields = Vec::new();
    for (frame_ordinal, frame) in idx.frames.iter().enumerate() {
        let raw = match frame.cmd {
            CMD_STRING_TABLES => {
                state.tables(&CDemoStringTables::decode(payload(demo, frame)?.as_slice())?);
                continue;
            }
            CMD_FULL_PACKET | CMD_SIGNON_PACKET | CMD_PACKET => payload(demo, frame)?,
            _ => continue,
        };
        let packet = if frame.cmd == CMD_FULL_PACKET {
            let full = CDemoFullPacket::decode(raw.as_slice())?;
            if let Some(snapshot) = full.string_table { state.tables(&snapshot); }
            match full.packet { Some(packet) => packet, None => continue }
        } else { CDemoPacket::decode(raw.as_slice())? };
        for (message_ordinal, message) in read_messages(packet.data())?.into_iter().enumerate() {
            if message.msg_type != 55 { continue; }
            let msg = CsvcMsgPacketEntities::decode(message.payload.as_slice())?;
            let mut observed = Vec::new();
            state.observe_audited_ordered(&msg, frame.tick(), -1, i32::MAX, i32::MIN,
                None, &mut no_fields, &mut legacy, frame.cmd == CMD_FULL_PACKET,
                None, Some(&mut observed))?;
            legacy.clear();
            for row in observed {
                ensure!(entries.len() < 262144, "bounded lifecycle event count");
                entries.push(OrderedEntry {
                    frame_ordinal, frame_offset: frame.frame_offset, frame_command: frame.cmd,
                    message_ordinal, entry_ordinal: row.entry_ordinal, tick: frame.tick(),
                    entity: row.entity, raw_command: row.command, kind: kind(row.command)?,
                    checkpoint: frame.cmd == CMD_FULL_PACKET, class_id: row.class_id,
                    serial: row.serial, full_wire14: None,
                    identity_source: if row.class_id.is_some() { "actual_decoder" } else { "Unknown" },
                    raw_decoder_class_id:row.class_id,
                    raw_decoder_class_name:row.class_id.map(|id|state.classes[id as usize].name.clone()),
                    raw_decoder_serial:row.serial,legacy_event_emitted:false,
                    chronological_class_id:None,chronological_serial:None,chronological_full_wire14:None,
                    chronology_state:"Unknown",identity_conflict:false,
                });
            }
        }
    }
    resolve(&mut entries)?;
    Ok(entries)
}

/// In-process lifecycle scan for consumers which emit their own compact report.
pub(crate) fn ordered_entity_lifecycle_data(demo: &[u8], idx: &index::DemoIndex) -> Result<serde_json::Value> {
    let entries = scan_ordered_entity_lifecycle(demo, idx)?;
    Ok(serde_json::json!({"schema":"ordered-entity-lifecycle-DATA.v1",
        "entries":entries,"initial_ever_state":"Unknown","commands_decoded":false,
        "native_qualified":false,"checkpoint_creates_are_original_spawns":false}))
}

/// Compact whole-source wire events, ordered by physical frame/message/entry.
/// A checkpoint create denotes restored state. Original chronology is separate.
pub fn ordered_entity_lifecycle(demo: &[u8], idx: &index::DemoIndex) -> Result<String> {
    let value = ordered_entity_lifecycle_data(demo, idx)?;
    let text = serde_json::to_string(&value)?;
    ensure!(text.len() <= 8*1024*1024, "bounded compact lifecycle JSON");
    Ok(text)
}

/// Inventory slots used by one class, including their reuse by other classes.
/// Resolve chronology on the whole stream before filtering the exported rows.
pub fn ordered_entity_lifecycle_class(
    demo: &[u8], idx: &index::DemoIndex, class_name: &str,
) -> Result<String> {
    let mut entries = scan_ordered_entity_lifecycle(demo, idx)?;
    let slots: BTreeSet<_> = entries.iter()
        .filter(|row| row.raw_decoder_class_name.as_deref() == Some(class_name))
        .map(|row| row.entity)
        .collect();
    entries.retain(|row| slots.contains(&row.entity));
    let text = serde_json::to_string(&serde_json::json!({
        "schema": "ordered-entity-lifecycle-class-DATA.v1",
        "class_name": class_name,
        "selected_slot_count": slots.len(),
        "entries": entries,
    }))?;
    ensure!(text.len() <= 8 * 1024 * 1024, "bounded class lifecycle JSON");
    Ok(text)
}

/// Report every physical create whose decoded class belongs to the requested set.
pub fn ordered_entity_creates_for_classes(
    demo: &[u8], idx: &index::DemoIndex, classes: &BTreeSet<&str>,
) -> Result<String> {
    let mut entries = scan_ordered_entity_lifecycle(demo, idx)?;
    entries.retain(|row| row.raw_command == 2 && row.raw_decoder_class_name.as_deref()
        .is_some_and(|class| classes.contains(class)));
    let text = serde_json::to_string(&serde_json::json!({
        "schema": "ordered-entity-creates-classes-DATA.v1", "class_names": classes, "entries": entries,
    }))?;
    ensure!(text.len() <= 8*1024*1024, "bounded class create JSON");
    Ok(text)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn e(frame:usize, command:u32, serial:Option<u32>, checkpoint:bool)->OrderedEntry {
        OrderedEntry { frame_ordinal:frame,frame_offset:frame as u64,frame_command:if checkpoint {13}else{7},
            message_ordinal:0,entry_ordinal:0,tick:10,entity:213,raw_command:command,
            kind:kind(command).unwrap(),checkpoint,class_id:serial.map(|_|41),serial,
            full_wire14:None,identity_source:if serial.is_some(){"actual_decoder"}else{"Unknown"},
            raw_decoder_class_id:serial.map(|_|41),raw_decoder_class_name:serial.map(|_|"CCSPlayerPawn".into()),
            raw_decoder_serial:serial,legacy_event_emitted:false,chronological_class_id:None,
            chronological_serial:None,chronological_full_wire14:None,chronology_state:"Unknown",identity_conflict:false }
    }
    #[test] fn ordered_lifecycle_pvs_leave_then_delete_retains_identity_until_real_delete() {
        let mut rows=vec![e(1,2,Some(914),false),e(2,1,Some(914),false),e(3,3,None,false),e(4,1,None,false)];
        resolve(&mut rows).unwrap();assert_eq!(rows[1].kind,"pvs_leave");assert_eq!(rows[2].kind,"delete");
        assert_eq!(rows[2].chronological_serial,Some(914));assert_eq!(rows[2].serial,None);assert_eq!(rows[3].chronological_serial,None);
    }
    #[test] fn ordered_lifecycle_reentry_and_new_generation_are_distinct_full_handles() {
        let mut rows=vec![e(1,2,Some(914),false),e(2,1,Some(914),false),e(3,2,Some(914),false),e(4,3,Some(914),false),e(5,2,Some(915),false)];
        resolve(&mut rows).unwrap();assert_eq!(rows[0].full_wire14,rows[2].full_wire14);
        assert_ne!(rows[2].full_wire14,rows[4].full_wire14);
    }
    #[test] fn ordered_lifecycle_same_tick_checkpoint_uses_physical_order_and_is_not_spawn() {
        let mut rows=vec![e(1,2,Some(914),false),e(2,2,Some(915),true),e(3,3,None,false)];
        resolve(&mut rows).unwrap();assert!(rows[1].checkpoint);assert!(!rows[0].checkpoint);
        assert_eq!(rows[2].chronological_serial,Some(914)); // snapshot did not replace original ledger
        rows.swap(0,1);assert!(resolve(&mut rows).is_err());
    }
    #[test] fn ordered_lifecycle_actual_decoder_checkpoint_conflict_is_sticky_until_original_create() {
        for with_leave in [false,true] {
            let serializer=Serializer{name:"CCSPlayerPawn".into(),fields:vec![]};
            let classes=[Class{class_id:0,name:"CCSPlayerPawn".into(),serializer:serializer.clone()},
                Class{class_id:1,name:"unused".into(),serializer}];
            let qf=QfMapper{idx:0,map:Default::default()};let huf=create_huffman_lookup_table().to_vec();
            let mut state=State{classes:&classes,qf:&qf,huf:&huf,entities:BTreeMap::new(),
                baselines:BTreeMap::new(),baseline_entries:vec![],alternate_baselines:BTreeMap::new(),
                non_transmitted:BTreeSet::new(),template:None};
            let mut cases=vec![(2,914,false),(2,915,true)];
            if with_leave{cases.push((1,0,false));}cases.push((3,0,false));cases.push((2,916,false));
            let(mut ordered,mut legacy,mut fields)=(Vec::new(),Vec::new(),Vec::new());
            for (frame,(command,serial,checkpoint))in cases.into_iter().enumerate(){
                let mut writer=BitWriter::new();writer.write_u_bit_var(213);writer.write_nbits(command,2);
                if command==2 {writer.write_nbits(0,1);writer.write_nbits(serial,17);writer.write_varint(0);
                    encode_paths(&mut writer,std::iter::empty::<&Vec<i32>>(),&huf).unwrap();}
                let packet=CsvcMsgPacketEntities{updated_entries:Some(1),entity_data:Some(writer.finish().into()),..Default::default()};
                let mut raw=Vec::new();state.observe_audited_ordered(&packet,10,-1,i32::MAX,i32::MIN,
                    None,&mut fields,&mut legacy,checkpoint,None,Some(&mut raw)).unwrap();
                assert_eq!(raw.len(),1);let r=raw.pop().unwrap();
                let mut row=e(frame,command,r.serial,checkpoint);row.class_id=r.class_id;
                row.raw_decoder_class_name=r.class_id.map(|i|classes[i as usize].name.clone());ordered.push(row);
            }
            resolve(&mut ordered).unwrap();
            assert_eq!(ordered[2].raw_decoder_serial,Some(915));assert!(ordered[2].identity_conflict);
            assert_eq!(ordered[2].chronological_full_wire14,None);
            if with_leave {assert_eq!(ordered[3].raw_decoder_serial,None);
                assert_eq!(ordered[3].chronology_state,"UnknownAfterIdentityConflict");}
            let last=ordered.last().unwrap();assert_eq!(last.chronological_serial,Some(916));
            let projected=ordered.iter().filter(|e|e.legacy_event_emitted).collect::<Vec<_>>();
            assert_eq!(projected.len(),legacy.len());
            for (raw,old)in projected.iter().zip(&legacy){
                assert_eq!(raw.raw_decoder_class_id,Some(old.class_id));assert_eq!(raw.raw_decoder_serial,Some(old.serial));
            }
            let mut ledger=BTreeMap::new();
            for (i,row)in ordered.iter().enumerate(){
                crate::recorded_command_minima::apply_original_lifecycle(&serde_json::to_value(row).unwrap(),&mut ledger).unwrap();
                if i==0 {assert_eq!(ledger.get(&213),Some(&((914<<14)|213,0)));}
                if i>=2 && i+1<ordered.len(){assert!(ledger.get(&213).is_none());}
            }
            assert_eq!(ledger.get(&213),Some(&((916<<14)|213,0)));
        }
    }
}

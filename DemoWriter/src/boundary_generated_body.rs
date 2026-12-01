//! Exact generated body state, borrowed from resident donor values rather than re-encoded.
use super::*;
use parser::second_pass::decoder::QuantalizedFloat;

const BODY_FIELDS: [&str; 4] = [
    "m_angRotation",
    "m_flRootBoneOffset_x",
    "m_flRootBoneOffset_y",
    "m_flRootBoneOffset_z",
];

fn flattened(demo: &[u8], idx: &index::DemoIndex) -> Result<csgoproto::CsvcMsgFlattenedSerializer> {
    let frame = idx
        .frames
        .iter()
        .find(|f| f.cmd == 4)
        .context("body transfer sendtables absent")?;
    let table = csgoproto::CDemoSendTables::decode(payload(demo, frame)?.as_slice())?;
    let mut reader = Bitreader::new(table.data());
    let size = reader.read_varint()?;
    Ok(csgoproto::CsvcMsgFlattenedSerializer::decode(
        reader.read_n_bytes(size as usize)?.as_slice(),
    )?)
}

fn descriptor(
    flat: &csgoproto::CsvcMsgFlattenedSerializer,
    class_name: &str,
    path: &[i32],
) -> Result<serde_json::Value> {
    let symbol = |index: Option<i32>| -> Result<Option<String>> {
        index
            .map(|i| {
                flat.symbols
                    .get(i as usize)
                    .cloned()
                    .context("body descriptor symbol absent")
            })
            .transpose()
    };
    let roots = flat
        .serializers
        .iter()
        .filter(|s| symbol(s.serializer_name_sym).ok().flatten().as_deref() == Some(class_name))
        .collect::<Vec<_>>();
    ensure!(roots.len() == 1, "body class serializer is ambiguous");
    let mut serializer = roots[0];
    for (depth, index) in path.iter().enumerate() {
        let id = *serializer
            .fields_index
            .get(*index as usize)
            .context("body descriptor index absent")?;
        let field = flat
            .fields
            .get(id as usize)
            .context("body descriptor absent")?;
        if depth + 1 == path.len() {
            ensure!(
                field.polymorphic_types.is_empty(),
                "body leaf is polymorphic"
            );
            return Ok(
                serde_json::json!({"type":symbol(field.var_type_sym)?,"name":symbol(field.var_name_sym)?,
                "bits":field.bit_count,"low_bits":field.low_value.map(f32::to_bits),"high_bits":field.high_value.map(f32::to_bits),
                "flags":field.encode_flags,"serializer":symbol(field.field_serializer_name_sym)?,"version":field.field_serializer_version,
                "send_node":symbol(field.send_node_sym)?,"encoder":symbol(field.var_encoder_sym)?,"callback":symbol(field.var_serializer_sym)?}),
            );
        }
        let name =
            symbol(field.field_serializer_name_sym)?.context("body descriptor child absent")?;
        let children = flat
            .serializers
            .iter()
            .filter(|s| {
                symbol(s.serializer_name_sym).ok().flatten().as_deref() == Some(&name)
                    && s.serializer_version.unwrap_or(0)
                        == field.field_serializer_version.unwrap_or(0)
            })
            .collect::<Vec<_>>();
        ensure!(children.len() == 1, "body child serializer is ambiguous");
        serializer = children[0];
    }
    anyhow::bail!("body descriptor path is empty")
}

#[derive(Clone, Debug, serde::Deserialize)]
pub struct BorrowedBodyMapping {
    pub donor_entity: i32,
    pub donor_class: u32,
    pub donor_serial: u32,
    pub target_entity: i32,
    pub target_class: u32,
    pub target_serial: u32,
    pub donor_paths: Vec<Vec<i32>>,
    pub target_paths: Vec<Vec<i32>>,
    pub ticks: Vec<BorrowedBodyTick>,
}

#[derive(Clone, Debug, serde::Deserialize)]
pub struct BorrowedBodyTick {
    pub donor_tick: i32,
    pub target_tick: i32,
}

/// Private operands prevent callers from pretending arbitrary bits came from a donor.
#[derive(Clone)]
pub struct BorrowedBodyValue {
    bits: Bits,
    name: String,
    decoder: Decoder,
    quantizer: Option<QuantalizedFloat>,
}
impl std::fmt::Debug for BorrowedBodyValue {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("BorrowedBodyValue")
            .field("name", &self.name)
            .field("wire", &self.bits.wire_hex())
            .field("decoder", &self.decoder)
            .finish()
    }
}

fn quantizer(decoder: &Decoder, qf: &QfMapper) -> Result<Option<QuantalizedFloat>> {
    match decoder {
        Decoder::QuantalizedFloatDecoder(index) => Ok(Some(
            *qf.map
                .get(&(*index as u32))
                .context("body field quantizer is absent")?,
        )),
        Decoder::QanglePresDecoder => Ok(None),
        _ => anyhow::bail!("generated body field has unsupported decoder {decoder:?}"),
    }
}

fn same_decoder(
    a: &Decoder,
    aq: Option<QuantalizedFloat>,
    b: &Decoder,
    bq: Option<QuantalizedFloat>,
) -> bool {
    match (a, b) {
        (Decoder::QuantalizedFloatDecoder(_), Decoder::QuantalizedFloatDecoder(_)) => {
            aq.is_some() && aq == bq
        }
        _ => a == b && aq == bq,
    }
}

fn leaf<'a>(classes: &'a [Class], class: u32, path: &[i32]) -> Result<&'a Field> {
    ensure!(
        !path.is_empty() && path.len() <= 6 && path.iter().all(|x| *x >= 0),
        "invalid generated body field path"
    );
    let mut fp = generate_fp();
    fp.path[..path.len()].copy_from_slice(path);
    fp.last = path.len() - 1;
    let field = find_field(
        &fp,
        &classes
            .get(class as usize)
            .context("generated body class absent")?
            .serializer,
    )?;
    ensure!(
        matches!(field, Field::Value(_)),
        "generated body path is not a scalar leaf"
    );
    Ok(field)
}
pub(super) fn restore_leaf<'a>(
    classes: &'a [Class],
    class: u32,
    path: &[i32],
) -> Result<&'a Field> {
    leaf(classes, class, path)
}

fn body_name(field: &Field) -> Result<String> {
    let name = field_name(field);
    ensure!(
        name.contains(".CBodyComponentBaseAnimGraph."),
        "generated field is not a body component field"
    );
    let bare = name
        .rsplit('.')
        .next()
        .context("generated body name absent")?;
    ensure!(
        BODY_FIELDS.contains(&bare),
        "field is outside generated body state allowlist"
    );
    Ok(bare.to_owned())
}

impl BorrowedBodyValue {
    pub fn wire_hex(&self) -> String {
        self.bits.wire_hex()
    }
    pub fn field_name(&self) -> &str {
        &self.name
    }
    pub(super) fn for_target(
        &self,
        field: &Field,
        decoder: &Decoder,
        qf: &QfMapper,
    ) -> Result<Bits> {
        ensure!(
            body_name(field)? == self.name,
            "borrowed body field name differs"
        );
        ensure!(
            same_decoder(
                &self.decoder,
                self.quantizer,
                decoder,
                quantizer(decoder, qf)?
            ),
            "borrowed body decoder semantics differ"
        );
        let mut reader = Bitreader::new(&self.bits.bytes);
        let before = reader
            .bits_remaining()
            .context("borrowed body bit reader")?;
        reader.decode(decoder, qf)?;
        let consumed = before
            - reader
                .bits_remaining()
                .context("borrowed body decode remainder")?;
        ensure!(
            consumed == self.bits.len,
            "borrowed body bits are not consumed exactly"
        );
        Ok(self.bits.clone())
    }
}

/// Build generic per-actor/per-window scheduled writes from donor baseline + packet state.
/// The scheduler supplies target lifetime checks, checkpoint/create copies and state tracking.
/// Missing donor values are errors. This API makes no absent-recipient-to-zero assumption.
pub fn borrow_generated_body_state(
    target: &[u8],
    donor: &[u8],
    mappings: &[BorrowedBodyMapping],
) -> Result<Vec<ScheduledFieldWrite>> {
    borrow_body(target, donor, mappings, false)
}

// Baseline borrowing is restricted to verified quantized zero root offsets.
// It does not manufacture a zero encoding or infer the recipient's default.
pub(super) fn borrow_baseline_root_zeros(
    target: &[u8],
    donor: &[u8],
    mappings: &[BorrowedBodyMapping],
) -> Result<Vec<ScheduledFieldWrite>> {
    borrow_body(target, donor, mappings, true)
}

fn body_table_message(
    tables: &mut Tables,
    state: &mut State<'_>,
    message: &NetMessage,
) -> Result<()> {
    tables.message(message)?;
    if message.msg_type == 51 {
        state.baselines.clear();
        state.baseline_entries.clear();
        state.alternate_baselines.clear();
    }
    state.tables(&tables.snapshot);
    Ok(())
}

fn borrow_body(
    target: &[u8],
    donor: &[u8],
    mappings: &[BorrowedBodyMapping],
    baseline_zero: bool,
) -> Result<Vec<ScheduledFieldWrite>> {
    ensure!(!mappings.is_empty(), "generated body mappings are empty");
    let tidx = index::DemoIndex::build(target)?;
    let didx = index::DemoIndex::build(donor)?;
    let tb = BoundaryBuilder::new(target, &tidx)?;
    let db = BoundaryBuilder::new(donor, &didx)?;
    let tflat = flattened(target, &tidx)?;
    let dflat = flattened(donor, &didx)?;
    let mut requested = BTreeSet::new();
    for map in mappings {
        ensure!(
            !map.ticks.is_empty()
                && !map.donor_paths.is_empty()
                && map.donor_paths.len() == map.target_paths.len(),
            "generated body mapping dimensions differ"
        );
        ensure!(
            map.ticks
                .windows(2)
                .all(|p| p[0].donor_tick < p[1].donor_tick && p[0].target_tick < p[1].target_tick),
            "generated body tick mappings must be strictly ordered"
        );
        ensure!(
            map.donor_paths.iter().collect::<BTreeSet<_>>().len() == map.donor_paths.len()
                && map.target_paths.iter().collect::<BTreeSet<_>>().len() == map.target_paths.len(),
            "duplicate generated body field mapping"
        );
        for (dp, tp) in map.donor_paths.iter().zip(&map.target_paths) {
            ensure!(
                descriptor(
                    &dflat,
                    &db.classes
                        .get(map.donor_class as usize)
                        .context("donor class absent")?
                        .serializer
                        .name,
                    dp
                )? == descriptor(
                    &tflat,
                    &tb.classes
                        .get(map.target_class as usize)
                        .context("target class absent")?
                        .serializer
                        .name,
                    tp
                )?,
                "generated body flattened descriptors differ"
            );
            let df = leaf(&db.classes, map.donor_class, dp)?;
            let tf = leaf(&tb.classes, map.target_class, tp)?;
            ensure!(
                body_name(df)? == body_name(tf)?,
                "generated body leaf names differ"
            );
            let dd = get_decoder_from_field(df)?;
            let td = get_decoder_from_field(tf)?;
            ensure!(
                same_decoder(&dd, quantizer(&dd, &db.qf)?, &td, quantizer(&td, &tb.qf)?),
                "generated body field decoder semantics differ"
            );
        }
        for tick in &map.ticks {
            requested.insert((tick.donor_tick, map.donor_entity));
        }
    }
    let mut state = State {
        classes: &db.classes,
        qf: &db.qf,
        huf: &db.huf,
        entities: ahash::AHashMap::new(),
        baselines: BTreeMap::new(),
        baseline_entries: Vec::new(),
        alternate_baselines: BTreeMap::new(),
        non_transmitted: BTreeSet::new(),
        template: None,
        decoded_class_baselines: ahash::AHashMap::new(),
    };
    let mut tables = Tables::default();
    let mut snapshots: BTreeMap<(i32, i32), (u32, u32, BTreeMap<SmallPath, Bits>)> = BTreeMap::new();
    for frame in &didx.frames {
        let messages = match frame.cmd {
            CMD_STRING_TABLES => {
                tables.overlay(CDemoStringTables::decode(
                    payload(donor, frame)?.as_slice(),
                )?);
                state.tables(&tables.snapshot);
                Vec::new()
            }
            CMD_FULL_PACKET => {
                let full = CDemoFullPacket::decode(payload(donor, frame)?.as_slice())?;
                if let Some(snapshot) = full.string_table {
                    tables.overlay(snapshot);
                    state.tables(&tables.snapshot);
                }
                full.packet
                    .map(|p| read_messages(p.data()))
                    .transpose()?
                    .unwrap_or_default()
            }
            CMD_SIGNON_PACKET | CMD_PACKET => {
                read_messages(CDemoPacket::decode(payload(donor, frame)?.as_slice())?.data())?
            }
            _ => Vec::new(),
        };
        for message in messages {
            match message.msg_type {
                44 | 45 | 51 => body_table_message(&mut tables, &mut state, &message)?,
                55 => state.packet(&message.payload)?,
                _ => {}
            }
        }
        for &(_, id) in requested.range((frame.tick(), i32::MIN)..=(frame.tick(), i32::MAX)) {
            let entity = state
                .entities
                .get(&id)
                .with_context(|| format!("donor entity {id} absent at tick {}", frame.tick()))?;
            let values = if baseline_zero {
                let data = state
                    .baselines
                    .get(&entity.class)
                    .context("donor class baseline absent")?;
                let mut baseline = Entity {
                    class: entity.class,
                    serial: entity.serial,
                    unknown: 0,
                    values: BTreeMap::new(),
                };
                update(
                    &mut Bitreader::new(data),
                    data,
                    &mut baseline,
                    &db.classes[entity.class as usize].serializer,
                    &db.qf,
                    &db.huf,
                )?;
                baseline.values
            } else {
                entity.values.clone()
            };
            snapshots.insert((frame.tick(), id), (entity.class, entity.serial, values));
        }
    }
    let mut writes = Vec::new();
    let mut unique = BTreeSet::new();
    for map in mappings {
        for tick in &map.ticks {
            let (class, serial, values) = snapshots
                .get(&(tick.donor_tick, map.donor_entity))
                .context("donor tick has no frame")?;
            ensure!(
                (*class, *serial) == (map.donor_class, map.donor_serial),
                "donor body lifetime differs"
            );
            for (dp, tp) in map.donor_paths.iter().zip(&map.target_paths) {
                ensure!(
                    unique.insert((tick.target_tick, map.target_entity, tp.clone())),
                    "duplicate generated body scheduled write"
                );
                let field = leaf(&db.classes, *class, dp)?;
                let decoder = get_decoder_from_field(field)?;
                let bits = values
                    .get(&SmallPath::from_slice(dp))
                    .with_context(|| {
                        format!(
                            "donor body field {dp:?} absent/default at tick {}",
                            tick.donor_tick
                        )
                    })?
                    .clone();
                if baseline_zero {
                    ensure!(
                        body_name(field)? != "m_angRotation",
                        "baseline reset must not borrow an angle"
                    );
                    let decoded = Bitreader::new(&bits.bytes).decode(&decoder, &db.qf)?;
                    ensure!(
                        matches!(decoded, Variant::F32(v) if v.to_bits()==0),
                        "donor baseline root offset is not explicit positive zero"
                    );
                }
                let value = BorrowedBodyValue {
                    bits,
                    name: body_name(field)?,
                    decoder,
                    quantizer: quantizer(&decoder, &db.qf)?,
                };
                value.for_target(
                    leaf(&tb.classes, map.target_class, tp)?,
                    &get_decoder_from_field(leaf(&tb.classes, map.target_class, tp)?)?,
                    &tb.qf,
                )?;
                writes.push(ScheduledFieldWrite {
                    tick: tick.target_tick,
                    entity_id: map.target_entity,
                    class_id: map.target_class,
                    serial: map.target_serial,
                    field_path: SmallPath::from_slice(tp),
                    value: ScheduledScalar::BorrowedBody(value),
                });
            }
        }
    }
    Ok(writes)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn table_value(bytes: &[u8], key: bool) -> Vec<u8> {
        let mut w = BitWriter::new();
        w.write_nbits(1, 1);
        w.write_nbits(key as u32, 1);
        if key {
            w.write_nbits(0, 1);
            w.write_bytes(b"45\0");
        }
        w.write_nbits(1, 1);
        w.write_nbits(bytes.len() as u32, 17);
        w.write_bytes(bytes);
        w.finish()
    }
    #[test]
    fn dynamic_baseline_create_update_clear_never_keeps_stale_values() {
        let mut tables = Tables::default();
        let qf = QfMapper {
            idx: 0,
            map: Default::default(),
        };
        let mut state = State {
            classes: &[],
            qf: &qf,
            huf: &[],
            entities: ahash::AHashMap::new(),
            baselines: BTreeMap::new(),
            baseline_entries: Vec::new(),
            alternate_baselines: BTreeMap::new(),
            non_transmitted: BTreeSet::new(),
            template: None,
            decoded_class_baselines: ahash::AHashMap::new(),
        };
        let create = csgoproto::CsvcMsgCreateStringTable {
            name: Some("instancebaseline".into()),
            num_entries: Some(1),
            string_data: Some(table_value(&[1], true).into()),
            ..Default::default()
        };
        body_table_message(
            &mut tables,
            &mut state,
            &NetMessage {
                msg_type: 44,
                payload: create.encode_to_vec(),
            },
        )
        .unwrap();
        assert_eq!(state.baselines.get(&45), Some(&vec![1]));
        let update = csgoproto::CsvcMsgUpdateStringTable {
            table_id: Some(0),
            num_changed_entries: Some(1),
            string_data: Some(table_value(&[2], false).into()),
            ..Default::default()
        };
        body_table_message(
            &mut tables,
            &mut state,
            &NetMessage {
                msg_type: 45,
                payload: update.encode_to_vec(),
            },
        )
        .unwrap();
        assert_eq!(state.baselines.get(&45), Some(&vec![2]));
        state.alternate_baselines.insert(165, 0);
        body_table_message(
            &mut tables,
            &mut state,
            &NetMessage {
                msg_type: 51,
                payload: vec![],
            },
        )
        .unwrap();
        assert!(
            state.baselines.is_empty()
                && state.baseline_entries.is_empty()
                && state.alternate_baselines.is_empty()
        );
        assert!(body_table_message(
            &mut tables,
            &mut state,
            &NetMessage {
                msg_type: 45,
                payload: update.encode_to_vec()
            }
        )
        .is_err());
    }
    #[test]
    fn quantizer_parameters_not_mapper_index_define_equivalence() {
        let a = QuantalizedFloat::new(14, Some(4), Some(-128.0), Some(128.0));
        let b = QuantalizedFloat::new(13, Some(4), Some(-128.0), Some(128.0));
        assert!(same_decoder(
            &Decoder::QuantalizedFloatDecoder(1),
            Some(a),
            &Decoder::QuantalizedFloatDecoder(9),
            Some(a)
        ));
        assert!(!same_decoder(
            &Decoder::QuantalizedFloatDecoder(1),
            Some(a),
            &Decoder::QuantalizedFloatDecoder(1),
            Some(b)
        ));
        assert!(!same_decoder(
            &Decoder::QanglePresDecoder,
            None,
            &Decoder::Qangle3Decoder(20),
            None
        ));
    }
    #[test]
    fn exact_donor_bits_require_complete_decoder_consumption() {
        let mut qf = QfMapper {
            idx: 1,
            map: Default::default(),
        };
        let q = QuantalizedFloat::new(14, Some(4), Some(-128.0), Some(128.0));
        qf.map.insert(0, q);
        let field = Field::Value(parser::first_pass::sendtables::ValueField {
            schema_type: None,
            name: "m_flRootBoneOffset_z".into(),
            full_name: "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_z".into(),
            decoder: Decoder::QuantalizedFloatDecoder(0),
            should_parse: true,
            prop_id: 0,
            vec_depth: None,
            collect_vec: false,
            vec_bytes: false,
        });
        let value = BorrowedBodyValue {
            bits: Bits {
                bytes: smallvec::smallvec![0x02, 0x3d],
                len: 15,
            },
            name: "m_flRootBoneOffset_z".into(),
            decoder: Decoder::QuantalizedFloatDecoder(0),
            quantizer: Some(q),
        };
        assert!(value
            .for_target(&field, &Decoder::QuantalizedFloatDecoder(0), &qf)
            .is_ok());
        let mut bad = value.clone();
        bad.bits.len = 16;
        assert!(bad
            .for_target(&field, &Decoder::QuantalizedFloatDecoder(0), &qf)
            .is_err());
        bad = value.clone();
        bad.name = "m_flRootBoneOffset_x".into();
        assert!(bad
            .for_target(&field, &Decoder::QuantalizedFloatDecoder(0), &qf)
            .is_err());
    }
}

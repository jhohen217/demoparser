//! Explicit scalar schema/encoding preflight. No entity lifetime or DEM mutation claim.
use super::*;

#[derive(Clone, Debug, serde::Serialize)]
pub struct ScheduledScalarEncodingAudit {
    pub tick: i32,
    pub entity_id: i32,
    pub class_id: u32,
    pub serial: u32,
    pub field_path: Vec<i32>,
    pub field_name: String,
    pub decoder: String,
    pub requested: String,
    pub decoded: String,
    pub bit_count: usize,
    pub wire_bits: String,
}

fn inspect_one(editor: &mut EntityEditor<'_>, write: &ScheduledFieldWrite) -> Result<ScheduledScalarEncodingAudit> {
    // The canonical encoder checks path, scalar kind and actual target decoder.
    let expected = match &write.value {
        ScheduledScalar::I32(n) => Variant::I32(*n),
        ScheduledScalar::U32(n) => Variant::U32(*n),
        ScheduledScalar::U64(n) => Variant::U64(*n),
        ScheduledScalar::F32(n) => Variant::F32(*n),
        ScheduledScalar::String(s) => Variant::String(s.clone()),
        _ => anyhow::bail!("scalar preflight accepts only I32/U32/U64/F32/String; other capabilities remain separate"),
    };
    let bits = editor.scheduled_field_bits(write)?;
    let class = &editor.state.classes[write.class_id as usize];
    let mut fp = generate_fp();
    fp.path[..write.field_path.len()].copy_from_slice(&write.field_path);
    fp.last = write.field_path.len()-1;
    let field = find_field(&fp, &class.serializer)?;
    let decoder = if matches!(field, Field::Vector(_)) { Decoder::UnsignedDecoder } else { get_decoder_from_field(field)? };
    let mut reader = Bitreader::new(&bits.bytes);
    let before = reader.bits_remaining().context("scalar bit count unavailable")?;
    let decoded = reader.decode(&decoder, editor.state.qf)?;
    ensure!(before-reader.bits_remaining().context("scalar bit count unavailable")? == bits.len,
        "actual scalar decoder consumed a different number of bits");
    let exact = match (&expected,&decoded) {
        (Variant::F32(a),Variant::F32(b)) => a.to_bits()==b.to_bits(),
        _ => expected==decoded,
    };
    ensure!(exact,"actual scalar decode does not equal the requested typed value");
    Ok(ScheduledScalarEncodingAudit {
        tick:write.tick,entity_id:write.entity_id,class_id:write.class_id,serial:write.serial,
        field_path:write.field_path.to_vec(),field_name:field_name(field),decoder:format!("{decoder:?}"),
        requested:format!("{expected:?}"),decoded:format!("{decoded:?}"),bit_count:bits.len,wire_bits:bits.wire_hex(),
    })
}

/// Verify actual schema-selected scalar encodings, including signed GameTick_t.
/// Applying still performs full generation/presence/create/overlap checks.
pub fn inspect_scheduled_scalar_encodings(demo:&[u8],writes:&[ScheduledFieldWrite]) -> Result<Vec<ScheduledScalarEncodingAudit>> {
    ensure!(!writes.is_empty(),"scalar encoding request is empty");
    let idx=index::DemoIndex::build(demo)?;
    let schema=BoundaryBuilder::new(demo,&idx)?;
    let mut editor=EntityEditor::new(&schema,EntityEdit::default());
    let mut keys=BTreeSet::new();
    writes.iter().map(|write| {
        ensure!((0..32768).contains(&write.entity_id)&&write.serial<(1<<17),"invalid requested entity/generation");
        ensure!(keys.insert((write.tick,write.entity_id,write.field_path)),"duplicate scalar request cell");
        inspect_one(&mut editor,write)
    }).collect()
}

#[cfg(test)]
#[path="boundary_scalar_encoding_audit_tests.rs"]
mod tests;

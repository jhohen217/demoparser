use super::*;
use parser::first_pass::sendtables::ValueField;

fn schema()->BoundaryBuilder {
    BoundaryBuilder { classes:vec![Class { class_id:0,name:"TickControl".into(),serializer:Serializer {
        name:"TickControl".into(),fields:vec![Field::Value(ValueField::new(Decoder::SignedDecoder,"m_nDeployTick")),
            Field::Value(ValueField::new(Decoder::UnsignedDecoder,"m_iWeaponGameplayAnimState"))],
    }}],qf:QfMapper {idx:0,map:Default::default()},huf:&[],stateful:Vec::new(),checkpoints:BTreeMap::new() }
}
fn request(value:ScheduledScalar)->ScheduledFieldWrite {
    ScheduledFieldWrite {tick:1,entity_id:435,class_id:0,serial:67,field_path:SmallPath::from_slice(&[0]),value}
}

#[test]
fn signed_scalar_audit_preserves_extremes_and_sentinels() {
    let b=schema();let mut e=EntityEditor::new(&b,EntityEdit::default());
    for n in [i32::MIN,-1,0,1,8934,140824,i32::MAX] {
        let a=inspect_one(&mut e,&request(ScheduledScalar::I32(n))).unwrap();
        assert_eq!(a.requested,format!("I32({n})"));assert_eq!(a.requested,a.decoded);
        assert_eq!(a.decoder,"SignedDecoder");
    }
}

#[test]
fn signed_scalar_audit_rejects_legacy_u32_and_wrong_decoder() {
    let b=schema();let mut e=EntityEditor::new(&b,EntityEdit::default());
    assert!(inspect_one(&mut e,&request(ScheduledScalar::U32(17868))).is_err());
    let mut wrong=request(ScheduledScalar::I32(8934));wrong.field_path=SmallPath::from_slice(&[1]);
    assert!(inspect_one(&mut e,&wrong).is_err());
    assert!(inspect_one(&mut e,&request(ScheduledScalar::TimeTicks(8934))).is_err());
}

#[test]
fn signed_scalar_existing_encoder_matches_legacy_word_without_double_scaling() {
    let b=schema();let mut e=EntityEditor::new(&b,EntityEdit::default());
    for n in [0,1,8934,140824,i32::MAX] {
        let bits=e.scheduled_field_bits(&request(ScheduledScalar::I32(n))).unwrap();
        assert!(bits==encode_varint((n as u32)*2));
    }
    assert!(e.scheduled_field_bits(&request(ScheduledScalar::I32(-1))).unwrap()==encode_varint(1));
}

#[test]
fn signed_scalar_unaligned_roundtrip_leaves_adjacent_bits() {
    let b=schema();let mut e=EntityEditor::new(&b,EntityEdit::default());
    for prefix in 0..8 {
        for n in [i32::MIN,-1,0,8934,i32::MAX] {
            let bits=e.scheduled_field_bits(&request(ScheduledScalar::I32(n))).unwrap();
            let mut w=BitWriter::new();w.write_nbits(0b1010101,prefix);
            for i in 0..bits.len {w.write_nbits(((bits.bytes[i/8]>>(i%8))&1).into(),1);}
            w.write_nbits(0b1011011,7);let bytes=w.finish();let mut r=Bitreader::new(&bytes);
            if prefix>0 {r.read_nbits(prefix).unwrap();}
            assert_eq!(r.decode(&Decoder::SignedDecoder,&b.qf).unwrap(),Variant::I32(n));
            assert_eq!(r.read_nbits(7).unwrap(),0b1011011);
        }
    }
}

use super::*;
use parser::first_pass::sendtables::ValueField;
use parser::second_pass::decoder::QuantalizedFloat;

fn mapper(bits: u32, flags: i32, low: f32, high: f32) -> QfMapper {
    let mut qf = QfMapper { idx: 18, map: Default::default() };
    qf.map.insert(17, QuantalizedFloat::new(bits, Some(flags), Some(low), Some(high)));
    qf
}

#[test]
fn scheduled_quantized_actual_velocity_quantizers_and_endpoints_decode() {
    for (count, low, high) in [(18, -4096.0, 4096.0), (20, -16384.0, 16384.0)] {
        let qf = mapper(count, 4, low, high);
        for value in [low, high, 0.0, -244.546875, -14.84375, 15.171875] {
            let (bits, audit) = encode_scheduled_quantized_f32(value, 0.04, &Decoder::QuantalizedFloatDecoder(17), &qf).unwrap();
            assert_eq!(audit.mapper_index, 17);
            assert_eq!(audit.bit_count, count);
            let mut reader = Bitreader::new(&bits.bytes);
            let Variant::F32(decoded) = reader.decode(&Decoder::QuantalizedFloatDecoder(17), &qf).unwrap() else { panic!("not a float") };
            assert_eq!(decoded.to_bits(), audit.decoded.to_bits());
            assert_eq!(audit.absolute_error, (f64::from(decoded)-f64::from(value)).abs());
            assert!(audit.absolute_error <= 0.04);
        }
    }
}

#[test]
fn scheduled_quantized_flags_and_zero_do_not_consume_following_unaligned_field() {
    for flags in 0..16 {
        let qf = mapper(9, flags, -7.25, 10.75);
        let layout = qf.map[&17].encoding_layout();
        for value in [layout.low, layout.high, 0.0, 1.2345] {
            let (bits, _) = encode_scheduled_quantized_f32(value, 0.2, &Decoder::QuantalizedFloatDecoder(17), &qf).unwrap();
            let mut writer = BitWriter::new();
            writer.write_nbits(5, 3);
            for i in 0..bits.len { writer.write_nbits(((bits.bytes[i/8]>>(i%8))&1).into(), 1); }
            writer.write_nbits(0b1011011, 7);
            let bytes = writer.finish();
            let mut reader = Bitreader::new(&bytes);
            assert_eq!(reader.read_nbits(3).unwrap(), 5);
            let before = reader.bits_remaining().unwrap();
            reader.decode(&Decoder::QuantalizedFloatDecoder(17), &qf).unwrap();
            assert_eq!(before-reader.bits_remaining().unwrap(), bits.len);
            assert_eq!(reader.read_nbits(7).unwrap(), 0b1011011);
        }
    }
    let qf = mapper(18, 4, -4096.0, 4096.0);
    assert!(qf.map[&17].encoding_layout().encode_zero);
    let (bits, audit) = encode_scheduled_quantized_f32(0.0, 0.0, &Decoder::QuantalizedFloatDecoder(17), &qf).unwrap();
    assert_eq!(bits.len, 1);
    assert_eq!(audit.absolute_error, 0.0);
}

#[test]
fn scheduled_quantized_rejects_nonfinite_outside_range_and_error_bound() {
    let qf = mapper(18, 4, -4096.0, 4096.0);
    let decoder = Decoder::QuantalizedFloatDecoder(17);
    for value in [f32::NAN, f32::INFINITY, f32::NEG_INFINITY, -4096.0005, 4096.0005] {
        assert!(encode_scheduled_quantized_f32(value, 10000.0, &decoder, &qf).is_err());
    }
    for tolerance in [-0.1, f32::NAN, f32::INFINITY, f32::NEG_INFINITY] {
        assert!(encode_scheduled_quantized_f32(0.0, tolerance, &decoder, &qf).is_err());
    }
    assert!(encode_scheduled_quantized_f32(0.12345, 0.0, &decoder, &qf).is_err());
    let (_, audit) = encode_scheduled_quantized_f32(0.12345, 0.04, &decoder, &qf).unwrap();
    assert!(audit.absolute_error > 0.0);
    assert!(encode_scheduled_quantized_f32(0.12345, (audit.absolute_error/2.0) as f32, &decoder, &qf).is_err());
}

#[test]
fn scheduled_quantized_wrong_decoder_missing_quantizer_and_noscale_refuse() {
    let qf = mapper(18, 4, -4096.0, 4096.0);
    for decoder in [Decoder::NoscaleDecoder, Decoder::FloatSimulationTimeDecoder, Decoder::UnsignedDecoder,
        Decoder::SignedDecoder, Decoder::QuantalizedFloatDecoder(16)] {
        assert!(encode_scheduled_quantized_f32(1.0, 0.04, &decoder, &qf).is_err());
    }
    for count in [0, 32] {
        let qf = mapper(count, 0, -4096.0, 4096.0);
        assert!(encode_scheduled_quantized_f32(1.0, 0.04, &Decoder::QuantalizedFloatDecoder(17), &qf).is_err());
    }
}

#[test]
fn scheduled_quantized_schema_selects_mapper_while_ordinary_f32_still_refuses() {
    let builder = BoundaryBuilder {
        classes: vec![Class { class_id: 0, name: "Control".into(), serializer: Serializer {
            name: "Control".into(), fields: vec![Field::Value(ValueField {
                schema_type: None,
                decoder: Decoder::QuantalizedFloatDecoder(17), name: "m_vecX".into(),
                full_name: "Control.m_vecX".into(), should_parse: true, prop_id: 0,
                vec_depth: None, collect_vec: false, vec_bytes: false,
            })],
        }}],
        qf: mapper(18, 4, -4096.0, 4096.0), huf: &[], stateful: Vec::new(), checkpoints: BTreeMap::new(),
    };
    let mut editor = EntityEditor::new(&builder, EntityEdit::default());
    let mut write = ScheduledFieldWrite { tick: 2689, entity_id: 95, class_id: 0, serial: 327,
        field_path: SmallPath::from_slice(&[0]), value: ScheduledScalar::F32(-244.546875) };
    assert!(editor.scheduled_field_bits(&write).is_err());
    write.value = ScheduledScalar::QuantizedF32 { value: -244.546875, max_abs_error: 0.04 };
    assert!(editor.scheduled_field_bits(&write).is_ok());
    write.field_path = SmallPath::from_slice(&[1]);
    assert!(editor.scheduled_field_bits(&write).is_err());
}

#[test]
fn scheduled_quantized_real_decode_not_quantize_result_is_the_error_oracle() {
    // A non-power-of-two range exercises the two f32 multiplication orders;
    // the actual velocity ranges above happen not to distinguish them.
    let qf = mapper(9, 4, -7.25, 10.75);
    let mut differences = 0;
    for i in 0..500 {
        let value = -7.25 + i as f32 * (18.0 / 500.0);
        let (_, audit) = encode_scheduled_quantized_f32(value, 0.05, &Decoder::QuantalizedFloatDecoder(17), &qf).unwrap();
        let mut quantizer = qf.map[&17];
        differences += usize::from(quantizer.quantize(value).to_bits() != audit.decoded.to_bits());
        assert_eq!(audit.absolute_error, (f64::from(audit.decoded)-f64::from(value)).abs());
    }
    assert!(differences > 0, "this fixture must exercise the f32 association difference");
}

#[test]
fn scheduled_quantized_root_offsets_preserve_every_already_decoded_value_exactly() {
    // Actual recipient root-offset descriptor: 14 bits, [-128, 128], encode zero.
    // An existing decoded wire value must not drop one code when inverted through
    // rounded f32 multiplication. This is a full wire-domain roundtrip control.
    let qf = mapper(14, 4, -128.0, 128.0);
    let decoder = Decoder::QuantalizedFloatDecoder(17);
    let layout = qf.map[&17].encoding_layout();
    for code in 0..(1 << layout.bit_count) {
        let mut writer = BitWriter::new();
        for enabled in [layout.round_down, layout.round_up, layout.encode_zero] {
            if enabled { writer.write_nbits(0, 1); }
        }
        writer.write_nbits(code, layout.bit_count);
        let bytes = writer.finish();
        let mut reader = Bitreader::new(&bytes);
        let Variant::F32(value) = reader.decode(&decoder, &qf).unwrap() else {
            panic!("root offset did not decode as f32");
        };
        let (_, audit) = encode_scheduled_quantized_f32(value, 0.0, &decoder, &qf)
            .unwrap_or_else(|error| panic!("wire code {code}, decoded {value}: {error}"));
        assert_eq!(audit.decoded.to_bits(), value.to_bits(), "wire code {code}");
        assert_eq!(audit.absolute_error, 0.0);
    }
}

#[test]
fn scheduled_quantized_exact_decode_copies_at_large_widths_keep_field_boundaries() {
    for flags in 0..16 {
        let qf = mapper(31, flags, -7.25, 10.75);
        let decoder = Decoder::QuantalizedFloatDecoder(17);
        let layout = qf.map[&17].encoding_layout();
        let last = (1u32 << layout.bit_count) - 1;
        for code in [0, 1, 127, 1025, 1 << 20, (1 << 30) + 37, last - 1, last] {
            if code > last { continue; }
            let mut writer = BitWriter::new();
            for enabled in [layout.round_down, layout.round_up, layout.encode_zero] {
                if enabled { writer.write_nbits(0, 1); }
            }
            writer.write_nbits(code, layout.bit_count);
            let raw = writer.finish();
            let mut reader = Bitreader::new(&raw);
            let Variant::F32(value) = reader.decode(&decoder, &qf).unwrap() else { panic!("not f32") };
            let (bits, audit) = encode_scheduled_quantized_f32(value, 0.0, &decoder, &qf)
                .unwrap_or_else(|error| panic!("flags {flags}, code {code}, value {value}: {error}"));
            assert_eq!(audit.decoded.to_bits(), value.to_bits());
            let mut writer = BitWriter::new();
            writer.write_nbits(5, 3);
            for i in 0..bits.len { writer.write_nbits(((bits.bytes[i/8] >> (i%8)) & 1).into(), 1); }
            writer.write_nbits(0b1011011, 7);
            let raw = writer.finish();
            let mut reader = Bitreader::new(&raw);
            assert_eq!(reader.read_nbits(3).unwrap(), 5);
            let Variant::F32(actual) = reader.decode(&decoder, &qf).unwrap() else { panic!("not f32") };
            assert_eq!(actual.to_bits(), value.to_bits());
            assert_eq!(reader.read_nbits(7).unwrap(), 0b1011011);
        }
    }
}

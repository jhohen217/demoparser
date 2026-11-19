//! Explicit three-component QAnglePres encoding, checked with the real parser.
use super::{Bits, BitWriter, Bitreader, Decoder, QfMapper, Variant};
use anyhow::{ensure, Context, Result};

fn decode(bits: &Bits, decoder: &Decoder, qf: &QfMapper) -> Result<[f32; 3]> {
    let mut reader = Bitreader::new(&bits.bytes);
    let before = reader.bits_remaining().context("angle readback length")?;
    let Variant::VecXYZ(value) = reader.decode(decoder, qf)? else {
        anyhow::bail!("angle decoder returned a non-vector");
    };
    ensure!(before - reader.bits_remaining().context("angle readback remainder")? == bits.len,
        "angle readback width mismatch");
    Ok(value)
}

fn encode_codes(codes: [u32; 3]) -> Bits {
    let mut writer = BitWriter::new();
    writer.write_nbits(7, 3); // All components explicit, including roll.
    for code in codes { writer.write_nbits(code, 20); }
    let len = writer.bits_written();
    Bits { bytes: writer.finish(), len }
}

pub(super) fn encode(angles: [f32; 3], max_abs_error: f32,
    decoder: &Decoder, qf: &QfMapper) -> Result<Bits> {
    ensure!(matches!(decoder, Decoder::QanglePresDecoder),
        "QAnglePres write does not match schema decoder {decoder:?}");
    ensure!(max_abs_error.is_finite() && max_abs_error >= 0.0,
        "angle error bound must be finite and nonnegative");
    let mut codes = [0; 3];
    for (axis, value) in angles.into_iter().enumerate() {
        ensure!(value.is_finite() && (-180.0..180.0).contains(&value),
            "angle must be finite and explicitly canonical (-180 <= angle < 180)");
        // Use the actual f32 decoder in a monotone search, rather than assuming
        // an algebraic inverse has identical rounding near the range endpoints.
        let (mut low, mut high) = (0u32, 1 << 20);
        let at = |code| -> Result<f32> {
            let mut trial = [0; 3]; trial[axis] = code;
            Ok(decode(&encode_codes(trial), decoder, qf)?[axis])
        };
        while low < high {
            let middle = low + (high-low)/2;
            if at(middle)? < value { low = middle+1; } else { high = middle; }
        }
        let candidates = [low.saturating_sub(1), low.min((1 << 20)-1)];
        let mut best = (f64::INFINITY, 0);
        for code in candidates {
            let error = (f64::from(at(code)?) - f64::from(value)).abs();
            if error < best.0 { best = (error, code); }
        }
        ensure!(best.0 <= f64::from(max_abs_error),
            "angle axis {axis} decoded error {} exceeds {max_abs_error}", best.0);
        codes[axis] = best.1;
    }
    let bits = encode_codes(codes);
    let actual = decode(&bits, decoder, qf)?;
    for (want, got) in angles.into_iter().zip(actual) {
        ensure!((f64::from(want)-f64::from(got)).abs() <= f64::from(max_abs_error),
            "complete angle readback exceeds bound");
    }
    Ok(bits)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn qf() -> QfMapper { QfMapper { idx: 0, map: Default::default() } }
    #[test]
    fn all_components_and_nonzero_roll_round_trip_exactly() {
        let qf = qf();
        let angles = [-90.0, 45.0, 22.5];
        let bits = encode(angles, 0.0, &Decoder::QanglePresDecoder, &qf).unwrap();
        assert_eq!(bits.len, 63);
        assert_eq!(bits.bytes[0] & 7, 7);
        assert_eq!(decode(&bits, &Decoder::QanglePresDecoder, &qf).unwrap(), angles);
    }
    #[test]
    fn edge_codes_and_decoder_rounding_are_inverted_exactly() {
        let qf = qf();
        for code in [0, 1, 17, 262143, 524287, 524288, 777777, 1048574, 1048575] {
            let original = encode_codes([code; 3]);
            let value = decode(&original, &Decoder::QanglePresDecoder, &qf).unwrap();
            let rebuilt = encode(value, 0.0, &Decoder::QanglePresDecoder, &qf).unwrap();
            assert!(original == rebuilt, "code {code}");
        }
    }
    #[test]
    fn explicit_error_bound_is_enforced() {
        let qf = qf();
        assert!(encode([1.2345; 3], 0.0, &Decoder::QanglePresDecoder, &qf).is_err());
        let bits = encode([1.2345; 3], 0.0002, &Decoder::QanglePresDecoder, &qf).unwrap();
        assert!((decode(&bits, &Decoder::QanglePresDecoder, &qf).unwrap()[0]-1.2345).abs() <= 0.0002);
    }
    #[test]
    fn rejects_wrong_decoder_and_invalid_inputs() {
        let qf = qf();
        assert!(encode([0.0; 3], 1.0, &Decoder::NoscaleDecoder, &qf).is_err());
        for bad in [f32::NAN, f32::INFINITY, -180.1, 180.0, 360.0] {
            assert!(encode([0.0, bad, 0.0], 1.0, &Decoder::QanglePresDecoder, &qf).is_err());
        }
        for bad in [-1.0, f32::INFINITY, f32::NAN] {
            assert!(encode([0.0; 3], bad, &Decoder::QanglePresDecoder, &qf).is_err());
        }
    }
}

//! Read-only, literal readback of every DEM_FullPacket checkpoint.
//!
//! The ordinary `roundtrip` command checks DEM_Packet streams, but a checkpoint
//! wraps an inner packet in CDemoFullPacket. Verify both layers before relying on
//! a restored demo's checkpoint for native seeking or a graft.

#[path = "../bitwriter.rs"]
mod bitwriter;
#[path = "../frame.rs"]
mod frame;

use anyhow::{bail, ensure, Context, Result};
use clap::Parser;
use memmap2::Mmap;
use prost::Message;
use std::fs::File;
use std::path::PathBuf;

#[derive(Parser)]
#[command(about = "Read-only DEM_FullPacket protobuf and inner-bitstream roundtrip")]
struct Args {
    demo: PathBuf,
    /// Check only checkpoints in this inclusive tick range.
    #[arg(long, default_value_t = i32::MIN)]
    from: i32,
    #[arg(long, default_value_t = i32::MAX)]
    to: i32,
}

struct Check {
    messages: usize,
    data_bytes: usize,
    literal_stream: bool,
}

fn verify_payload(raw: &[u8]) -> Result<Check> {
    let full =
        csgoproto::CDemoFullPacket::decode(raw).context("could not decode CDemoFullPacket")?;
    let rebuilt_full = full.encode_to_vec();
    ensure!(
        rebuilt_full == raw,
        "CDemoFullPacket protobuf differs after decode/encode ({} -> {} bytes)",
        raw.len(),
        rebuilt_full.len()
    );
    let readback = csgoproto::CDemoFullPacket::decode(rebuilt_full.as_slice())?;
    ensure!(
        readback == full,
        "CDemoFullPacket protobuf readback differs"
    );
    let packet = full.packet.context("checkpoint has no CDemoPacket")?;
    let data = packet.data.context("checkpoint packet has no data")?;
    let messages = std::panic::catch_unwind(|| bitwriter::read_messages(&data))
        .map_err(|_| anyhow::anyhow!("checkpoint inner packet decoder panicked on malformed data"))?
        .context("could not decode checkpoint inner packet messages")?;
    let (rebuilt_data, bits) = bitwriter::write_messages_with_bits(&messages);
    ensure!(
        bitwriter::streams_match(&data, &rebuilt_data, bits),
        "checkpoint inner packet differs in meaningful bits after decode/encode"
    );
    ensure!(
        data.len() == rebuilt_data.len(),
        "checkpoint inner packet length differs after decode/encode ({} -> {} bytes)",
        data.len(),
        rebuilt_data.len()
    );
    // The Source 2 bitstream can carry ignored high padding bits in its last
    // byte, so report full-byte identity separately from meaningful-bit identity.
    Ok(Check {
        messages: messages.len(),
        data_bytes: data.len(),
        literal_stream: data.as_ref() == rebuilt_data,
    })
}

fn run(args: Args) -> Result<()> {
    ensure!(args.from <= args.to, "--from exceeds --to");
    let file = File::open(&args.demo)
        .with_context(|| format!("could not open {}", args.demo.display()))?;
    let demo = unsafe { Mmap::map(&file)? };
    let (frames, end) = frame::scan(&demo)?;
    ensure!(end == demo.len(), "outer frame scan stopped before EOF");
    let mut total = 0usize;
    let mut checked = 0usize;
    let mut messages = 0usize;
    let mut data_bytes = 0usize;
    let mut literal_streams = 0usize;
    let mut padded_streams = Vec::new();
    let mut checked_ticks = Vec::new();
    for f in &frames {
        if f.cmd != frame::CMD_FULL_PACKET {
            continue;
        }
        total += 1;
        if f.tick() < args.from || f.tick() > args.to {
            continue;
        }
        let raw = if f.compressed {
            snap::raw::Decoder::new()
                .decompress_vec(f.payload(&demo))
                .with_context(|| {
                    format!(
                        "checkpoint frame {} tick {}: Snappy decode",
                        f.index,
                        f.tick()
                    )
                })?
        } else {
            f.payload(&demo).to_vec()
        };
        let result = verify_payload(&raw)
            .with_context(|| format!("checkpoint frame {} tick {}", f.index, f.tick()))?;
        println!(
            "checkpoint tick {:>7} frame {:>6} envelope {:>7} inner {:>7} messages {}",
            f.tick(),
            f.index,
            raw.len(),
            result.data_bytes,
            result.messages
        );
        checked += 1;
        checked_ticks.push(f.tick());
        messages += result.messages;
        data_bytes += result.data_bytes;
        if result.literal_stream {
            literal_streams += 1;
        } else {
            padded_streams.push(f.tick());
        }
    }
    if checked == 0 {
        bail!("no DEM_FullPacket in selected tick range (file contains {total})");
    }
    println!("file                 {}", args.demo.display());
    println!("checkpoints in file  {total}");
    println!("checkpoints checked  {checked}");
    println!("checkpoint ticks     {checked_ticks:?}");
    println!("protobuf exact       {checked}/{checked}");
    println!("inner bits exact     {checked}/{checked}");
    println!("inner bytes exact    {literal_streams}/{checked}");
    println!("messages decoded     {messages}");
    println!("inner data bytes     {data_bytes}");
    if !padded_streams.is_empty() {
        println!("padding-only ticks   {padded_streams:?}");
        bail!("inner checkpoint bytes are not literally identical after roundtrip");
    }
    Ok(())
}

fn main() -> Result<()> {
    run(Args::parse())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fullpacket_and_inner_stream_roundtrip() {
        let inner = bitwriter::write_messages(&[
            bitwriter::NetMessage {
                msg_type: 4,
                payload: vec![1, 2, 3],
            },
            bitwriter::NetMessage {
                msg_type: 42,
                payload: vec![0, 255],
            },
        ]);
        let full = csgoproto::CDemoFullPacket {
            string_table: Some(csgoproto::CDemoStringTables::default()),
            packet: Some(csgoproto::CDemoPacket {
                data: Some(inner.into()),
            }),
        };
        let checked = verify_payload(&full.encode_to_vec()).unwrap();
        assert_eq!(checked.messages, 2);
    }

    #[test]
    fn missing_inner_packet_fails_closed() {
        let full = csgoproto::CDemoFullPacket::default();
        assert!(verify_payload(&full.encode_to_vec()).is_err());
    }

    #[test]
    fn invalid_inner_stream_fails_closed() {
        let full = csgoproto::CDemoFullPacket {
            string_table: None,
            packet: Some(csgoproto::CDemoPacket {
                data: Some(vec![255, 255].into()),
            }),
        };
        assert!(verify_payload(&full.encode_to_vec()).is_err());
    }

    #[test]
    fn unrecognized_protobuf_field_is_not_silently_dropped() {
        let full = csgoproto::CDemoFullPacket {
            string_table: None,
            packet: Some(csgoproto::CDemoPacket {
                data: Some(Vec::new().into()),
            }),
        };
        let mut encoded = full.encode_to_vec();
        encoded.extend_from_slice(&[0x18, 0x01]); // Unknown field 3.
        assert!(verify_payload(&encoded).is_err());
    }

    #[test]
    fn padding_difference_is_detected_separately() {
        let mut inner = bitwriter::write_messages(&[bitwriter::NetMessage {
            msg_type: 4,
            payload: vec![1],
        }]);
        *inner.last_mut().unwrap() |= 0x80;
        let full = csgoproto::CDemoFullPacket {
            string_table: None,
            packet: Some(csgoproto::CDemoPacket {
                data: Some(inner.into()),
            }),
        };
        assert!(
            !verify_payload(&full.encode_to_vec())
                .unwrap()
                .literal_stream
        );
    }
}

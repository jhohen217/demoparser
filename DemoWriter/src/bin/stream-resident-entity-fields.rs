use anyhow::{ensure, Context, Result};
use std::fs::{self, File};
use std::io::{BufReader, BufWriter};

fn main() -> Result<()> {
    let mut args: Vec<_> = std::env::args_os().skip(1).collect();
    let include_packet_roles = args.first().is_some_and(|value| value == "--packet-roles");
    if include_packet_roles {
        args.remove(0);
    }
    ensure!(args.len() == 2, "usage: stream-resident-entity-fields [--packet-roles] <demo> <queries.jsonl>");
    let demo = fs::read(&args[0]).context("read source demo")?;
    let mut queries = BufReader::new(File::open(&args[1]).context("open resident query groups")?);
    let mut output = BufWriter::new(std::io::stdout().lock());
    demo_writer::write_resident_field_stream_with_packet_roles(&demo, &mut queries, &mut output, include_packet_roles)
}

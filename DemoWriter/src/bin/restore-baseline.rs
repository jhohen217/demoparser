//! Experimental standalone baseline bitstream editor for demo restoration.
use anyhow::{bail, Context, Result};
use std::io::Write;
use std::path::PathBuf;

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if args.first().is_some_and(|a| a == "inspect") {
        if args.len() != 4 {
            bail!("usage: restore-baseline inspect <schema-demo> <baseline-in> <class-id>");
        }
        let demo = std::fs::read(&args[1]).context("read schema demo")?;
        let baseline = std::fs::read(&args[2]).context("read instance baseline")?;
        let class_id = args[3].parse::<usize>().context("class id")?;
        println!(
            "{}",
            demo_writer::inspect_restore_baseline(&demo, &baseline, class_id)?
        );
        return Ok(());
    }
    if args.first().is_some_and(|a| a == "raw") {
        if args.len() != 7 {
            bail!("usage: restore-baseline raw <schema-demo> <baseline-in> <baseline-out> <class-id> <field-path-comma-separated> <encoded-hex>");
        }
        let demo = std::fs::read(&args[1]).context("read schema demo")?;
        let baseline = std::fs::read(&args[2]).context("read instance baseline")?;
        let class_id = args[4].parse::<usize>().context("class id")?;
        let path = args[5]
            .split(',')
            .map(|part| part.parse::<i32>())
            .collect::<std::result::Result<Vec<_>, _>>()
            .context("field path")?;
        if args[6].len() % 2 != 0 {
            bail!("encoded hex must have an even number of characters");
        }
        let encoded = (0..args[6].len())
            .step_by(2)
            .map(|at| u8::from_str_radix(&args[6][at..at + 2], 16))
            .collect::<std::result::Result<Vec<_>, _>>()
            .context("encoded hex")?;
        let result =
            demo_writer::append_restore_baseline_raw(&demo, &baseline, class_id, &path, &encoded)?;
        let mut out = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&args[3])
            .context("create baseline output")?;
        out.write_all(&result)?;
        println!(
            "{} -> {} bytes; class {class_id}, path {:?}, raw {}",
            baseline.len(),
            result.len(),
            path,
            args[6]
        );
        return Ok(());
    }
    if args.first().is_some_and(|a| a == "bits") {
        if args.len() != 8 {
            bail!("usage: restore-baseline bits <schema-demo> <baseline-in> <baseline-out> <class-id> <field-path-comma-separated> <encoded-hex> <bit-length>");
        }
        let demo = std::fs::read(&args[1]).context("read schema demo")?;
        let baseline = std::fs::read(&args[2]).context("read instance baseline")?;
        let class_id = args[4].parse::<usize>().context("class id")?;
        let path = args[5]
            .split(',')
            .map(|part| part.parse::<i32>())
            .collect::<std::result::Result<Vec<_>, _>>()
            .context("field path")?;
        if args[6].len() % 2 != 0 {
            bail!("encoded hex must have an even number of characters");
        }
        let encoded = (0..args[6].len())
            .step_by(2)
            .map(|at| u8::from_str_radix(&args[6][at..at + 2], 16))
            .collect::<std::result::Result<Vec<_>, _>>()
            .context("encoded hex")?;
        let bit_length = args[7].parse::<usize>().context("bit length")?;
        let result = demo_writer::append_restore_baseline_bits(
            &demo, &baseline, class_id, &path, &encoded, bit_length,
        )?;
        let mut out = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&args[3])
            .context("create baseline output")?;
        out.write_all(&result)?;
        println!(
            "{} -> {} bytes; class {class_id}, path {:?}, bits {}:{}",
            baseline.len(),
            result.len(),
            path,
            args[6],
            bit_length
        );
        return Ok(());
    }
    if args.len() != 6 {
        bail!("usage: restore-baseline <schema-demo> <baseline-in> <baseline-out> <class-id> <field-path-comma-separated> <unsigned-value>");
    }
    let demo = std::fs::read(&args[0]).context("read schema demo")?;
    let baseline = std::fs::read(&args[1]).context("read instance baseline")?;
    let class_id = args[3].parse::<usize>().context("class id")?;
    let path = args[4]
        .split(',')
        .map(|part| part.parse::<i32>())
        .collect::<std::result::Result<Vec<_>, _>>()
        .context("field path")?;
    let value = args[5].parse::<u32>().context("scalar value")?;
    let result =
        demo_writer::append_restore_baseline_scalar(&demo, &baseline, class_id, &path, value)?;
    let destination = PathBuf::from(&args[2]);
    let mut out = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&destination)
        .with_context(|| format!("create {}", destination.display()))?;
    out.write_all(&result)?;
    println!(
        "{} -> {} bytes; class {class_id}, path {:?}, value {value}",
        baseline.len(),
        result.len(),
        path
    );
    Ok(())
}

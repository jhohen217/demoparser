//! CPU preparation/application of six current donor groups with20 closed defaults.
//! No native processes are launched; the Python child only replays stored proof.
use anyhow::{ensure, Context, Result};
use demo_writer::{ScheduledScalar, SystemicBodyMapping};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{io::Write, path::Path, process::Command};

const QUALIFIER: &str = "tools/weapon_zoo/qualify_generated_body_zero_restore_14188_v2.py";
const QUALIFIER_SHA: &str = "9778B6E49CF80CDB31B055B92F7C958BB378AC3956EFDCF8ED92C821E580BF53";
const PYTHON: &str = "C:/Users/JIMMY/AppData/Local/Programs/Python/Python312/python.exe";
const PYTHON_SHA: &str = "42AC541168E97DEDB9AABD8BE335539FC41C682E414B9E8D137B164FB68683B0";
fn digest(bytes: &[u8]) -> String {
    format!("{:X}", Sha256::digest(bytes))
}
fn pinned(path: &str, hash: &str) -> Result<Vec<u8>> {
    ensure!(
        hash.len() == 64 && hash.bytes().all(|c| c.is_ascii_hexdigit()),
        "pin is not SHA256"
    );
    let bytes = std::fs::read(path).with_context(|| format!("read pinned input {path}"))?;
    ensure!(
        digest(&bytes) == hash.to_ascii_uppercase(),
        "pinned input changed: {path}"
    );
    Ok(bytes)
}
fn main() -> Result<()> {
    let a = std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(a.len()==11 && ["prepare","apply"].contains(&a[0].as_str()),
        "usage: graft-generated-body-state-v3 prepare|apply target.dem mapping.json MAPPING_SHA native-result.json RESULT_SHA native-plan.json PLAN_SHA contract.json CONTRACT_SHA new-output");
    ensure!(!Path::new(&a[10]).exists(), "output exists");
    let target = std::fs::read(&a[1])?;
    let mapping_bytes = pinned(&a[2], &a[3])?;
    let mapping: SystemicBodyMapping = serde_json::from_slice(&mapping_bytes)?;
    demo_writer::validate_systemic_body_mapping(&mapping)?;
    ensure!(
        digest(&target) == mapping.target_sha256,
        "target candidate pin changed"
    );
    let receipt: Value = serde_json::from_slice(&pinned(&a[4], &a[5])?)?;
    pinned(&a[6], &a[7])?;
    pinned(&a[8], &a[9])?;
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let qp = root.join(QUALIFIER);
    pinned(qp.to_str().context("qualifier path")?, QUALIFIER_SHA)?;
    pinned(PYTHON, PYTHON_SHA)?;
    // Do not trust an existing qualification JSON or native_zero_qualified flag.
    // Reopen exact result/plan/contract/session/raw/producer pins and replay the
    // original engine/context/typed two-pass validator on this invocation.
    let code="import sys,json; from tools.weapon_zoo.qualify_generated_body_zero_restore_14188_v2 import qualify; print(json.dumps(qualify(*sys.argv[1:]),allow_nan=False))";
    let output = Command::new(PYTHON)
        .current_dir(root)
        .arg("-c")
        .arg(code)
        .args(&a[4..10])
        .output()?;
    ensure!(
        output.status.success(),
        "closed native qualification rejected: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let qualified: Value =
        serde_json::from_slice(&output.stdout).context("qualification output is not exact JSON")?;
    let sources = qualified["qualification_sources"]
        .as_object()
        .context("qualification source pins absent")?;
    let matching = sources
        .iter()
        .filter(|(p, _)| Path::new(p).canonicalize().ok() == qp.canonicalize().ok())
        .collect::<Vec<_>>();
    ensure!(
        matching.len() == 1 && matching[0].1.as_str() == Some(QUALIFIER_SHA),
        "actual qualification source pin differs"
    );
    for (p, h) in sources {
        pinned(p, h.as_str().context("qualification source hash absent")?)?;
    }
    let proof = demo_writer::qualify_systemic_native_body_zero_restore(
        &mapping,
        &receipt,
        &qualified,
        &digest(&target),
    )?;
    let donors = mapping
        .groups
        .iter()
        .map(|g| pinned(&g.donor, &g.donor_sha256))
        .collect::<Result<Vec<_>>>()?;
    let writes =
        demo_writer::borrow_systemic_generated_body_state(&target, &donors, &mapping, &proof)?;
    let rows=writes.iter().map(|w|match &w.value {
        ScheduledScalar::BorrowedBody(v)=>serde_json::json!({"tick":w.tick,"entity":w.entity_id,"class_id":w.class_id,"serial":w.serial,
            "field_path":w.field_path,"field_name":v.field_name(),"wire_bits":v.wire_hex()}),_=>unreachable!()}).collect::<Vec<_>>();
    if a[0] == "prepare" {
        let report = serde_json::json!({"schema":"systemic-generated-body-state-preparation.v3","DEM_written":false,"acceptance":false,
            "target_sha256":digest(&target),"mapping_sha256":a[3],"native_result":{"path":a[4],"sha256":a[5]},
            "native_plan":{"path":a[6],"sha256":a[7]},"contract":{"path":a[8],"sha256":a[9]},"native_qualification":qualified,
            "qualification_replayed_on_invocation":true,"internal_recipient_resets":0,"restore_tick":mapping.restore_tick,
            "donor_groups":mapping.groups.iter().map(|g|serde_json::json!({"window":g.window,"donor":g.donor,"sha256":g.donor_sha256})).collect::<Vec<_>>(),
            "borrowed_writes":rows});
        let mut f = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&a[10])?;
        f.write_all(serde_json::to_string_pretty(&report)?.as_bytes())?;
        println!("prepared40000 exact generated-body writes; no DEM changed");
    } else {
        let (out, count) =
            demo_writer::apply_scheduled_entity_writes_with_create(&target, writes, true)?;
        let mut f = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&a[10])?;
        f.write_all(&out)?;
        println!(
            "applied {count} lifetime/checkpoint scoped body writes; {} -> {} bytes",
            target.len(),
            out.len()
        );
    }
    Ok(())
}

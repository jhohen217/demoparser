"""Read clock fields in an already-owned CS2 session; never sends commands."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import native_build_14188 as build
import read_owned_body_context_14188_v7 as owned
from demo_clock_runtime_snapshot_14188_v1 import snapshot

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    owned.require(not args.out.exists(), "Create-new output required")
    session = json.loads(args.session.read_text())
    pins = build.verify_inputs()
    reader = build.Reader(session["cs2_pid"])
    try:
        expected = session["expected_process_start_utc_ticks"]
        token = session["owner_token"]
        owner = owned.owned_process(reader, expected, token)
        modules = owned.loaded_modules(reader)
        client, cp = modules["client.dll"]
        engine, ep = modules["engine2.dll"]
        owned.require(cp.resolve() == (owned.GAME / "csgo/bin/win64/client.dll").resolve()
                      and ep.resolve() == (owned.GAME / "bin/win64/engine2.dll").resolve(),
                      "Loaded module paths differ")
        reader.verified_engine2_service(engine)
        reader.verified_client_clock(client)
        observations = [snapshot(reader, engine), snapshot(reader, engine)]
        owned.require(owned.owned_process(reader, expected, token) == owner
                      and owned.loaded_modules(reader) == modules,
                      "Owned process or modules changed during read")
        for path in (Path(__file__), Path(owned.__file__), Path(build.__file__),
                     ROOT / "tools/weapon_zoo/demo_clock_runtime_snapshot_14188_v1.py"):
            pins[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        report = {"schema": "owned-demo-clock-root-read.14188.v1",
                  "observed_utc": datetime.now(timezone.utc).isoformat(),
                  "pid": session["cs2_pid"], "ownership": owner, "pins": pins,
                  "observations": observations, "public_cursor_read": False,
                  "console_commands": [], "images": 0, "acceptance": False,
                  "limit": "Raw clock observations only; no function-pointer calls or packet/cursor equivalence claim."}
        with args.out.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps({"output": str(args.out), "available": [r["available"] for r in observations]}))
    finally:
        reader.close()

if __name__ == "__main__":
    main()

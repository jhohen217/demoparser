#!/usr/bin/env python3
"""Prepare or run a short bounded no-frame integer demo_step_tick probe at requested256FPS.

Preparation is read-only. Execution is fail-closed until a separately pinned
current-server argument-zero review is added to the plan. Each trial has one
explicit seek, one bounded-step dispatch, and two exact cursor brackets; no
automatic retry, resume, corrective seek, recording, screenshot, or frame dump.
"""
from __future__ import annotations

import argparse
import ctypes as C
import datetime as dt
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
SIMPLE = ROOT / "reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/run_corrected_combined_noimage_14188_v14.py"
SIMPLE_SHA = "04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841"
OWNED = ROOT / "reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/owned_noimage_helper_14188_v1.py"
OWNED_SHA = "066AF387A5AAEAEB2A9A1EB998661F47EAEAC13EF88728BF315E4758EE32150B"
CLOSURE = Path("H:/ag2-parity/native-finalization-20260930/run-v28-paired-renderer-side-camera-v2.py")
CLOSURE_SHA = "B656F6E1D9AC7C81A1EE191598E7F1ECDC9D19AACC0CC5E73E95E9B0E03319D9"
FAST_GUARD = ROOT / "tools/ag2_reenact_pilot/fast_owned_guard_14188_v3.py"
FAST_GUARD_SHA = "A254804B76E8617A9CA2D7601BCDF7D61F2C38CD5C0E8A37997D56E7639879CF"
WORKER_EXE = Path("C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
CENSUS = ROOT / "tools/collect_conversion_lane_census_14188_v2.ps1"
CENSUS_SHA = "8B1C731AD0DBA8DD2D4430D9F187FF8EA76E05CF5934A04E9ABA4C40BF7815F7"
PORT = 31402
SERVER_SHA = "3541E46A3193FCF1151E97CE19CD4DAF86C5FDB2889033C2BAB1D4CC7F555B9C"
ENGINE2_SHA = "D51F38D013ADC2E97448116E0FE3BDDB31CF2340A18C353D3CE46AABA520D712"
STATIC_ARG0_REVIEW = ROOT / "reports/build-transition-14188-20261001/demo-step-bounded-probe-admission-v2.json"
STATIC_ARG0_REVIEW_SHA = "2F3DC503984886C884E8D0EFAADD5160DBAC67E2721DD2897F89CA00363AF0AD"
DEFAULT_CANDIDATE = ROOT / ".scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem"
DEFAULT_CANDIDATE_SHA = "8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893"
PROFILE = "demo-step-precision-probe.14188.v4"
MAX_SEMANTIC_SECONDS = 360
POST_FENCE_SECONDS = 180

TRIALS = [
    {"id": "integer-one-backward-144-fps256", "anchor_tick": 7750, "seek_tick": 144, "argument_literal": "1"},
    {"id": "integer-one-backward-1548-fps256", "anchor_tick": 7750, "seek_tick": 1548, "argument_literal": "1"},
]


class ProbeError(RuntimeError):
    pass


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest().upper()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ProbeError(message)


def pin(path: Path, expected: str | None = None) -> dict[str, Any]:
    path = Path(path).resolve(strict=True)
    digest = sha(path)
    if expected is not None:
        require(digest == expected, f"pinned input changed: {path}")
    return {"path": str(path), "sha256": digest, "bytes": path.stat().st_size}


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, f"cannot load pinned helper {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def verify_arg0_review(path: Path, digest: str) -> dict[str, Any]:
    """Require an explicit independent current-binary proof before any launch.

    This runner records empirical cursor movement; the proof gate only admits
    the tested zero argument after its native call semantics have been reviewed.
    """
    proof_pin = pin(path, digest)
    proof = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(type(proof) is dict, "arg0 review must be a JSON object")
    require((proof.get("server_sha256") == SERVER_SHA or proof.get("engine2_sha256") == ENGINE2_SHA) and
            proof.get("command") == "demo_step_tick" and proof.get("argument") == 0 and
            proof.get("independent_source_review") is True and
            isinstance(proof.get("semantics_summary"), str) and proof["semantics_summary"].strip(),
            "arg0 review does not bind the current server and exact command argument")
    require(proof.get("qualified_for_bounded_probe") is True,
            "arg0 review does not admit the bounded measurement")
    return {"pin": proof_pin, "schema": proof.get("schema"),
            "semantics_summary": proof["semantics_summary"]}


def prepare_plan(plan_path: Path, output: Path, candidate: Path, candidate_sha: str,
                 arg0_review: Path | None = None, arg0_review_sha: str | None = None) -> dict[str, Any]:
    plan_path = Path(plan_path).resolve()
    output = Path(output).resolve()
    candidate = Path(candidate).resolve(strict=True)
    require(plan_path.drive.lower() == "c:" and not plan_path.exists(),
            "plan must be a create-new C: file")
    require(output.drive.lower() == "c:" and output.parent == ROOT / ".scratch" and not output.exists(),
            "run output must be a create-new direct child of C: .scratch")
    require(candidate == DEFAULT_CANDIDATE.resolve(strict=True) and sha(candidate) == candidate_sha.upper() == DEFAULT_CANDIDATE_SHA,
            "candidate path/hash is not the closed cumulative current-build demo")
    require(sha(SIMPLE) == SIMPLE_SHA and sha(OWNED) == OWNED_SHA and
            sha(CLOSURE) == CLOSURE_SHA and sha(FAST_GUARD) == FAST_GUARD_SHA and
            sha(CENSUS) == CENSUS_SHA and sha(STATIC_ARG0_REVIEW) == STATIC_ARG0_REVIEW_SHA,
            "one or more inherited no-image ownership/fence inputs changed")
    static_arg0 = json.loads(STATIC_ARG0_REVIEW.read_text(encoding="utf-8-sig"))
    require(static_arg0.get("engine2_sha256") == ENGINE2_SHA and
            "accepted by callback" in static_arg0.get("static_findings", {}).get("explicit_zero", ""),
            "static current-engine argument-zero evidence differs")
    simple = load(SIMPLE, "step_precision_noimage_v14")
    base_plan = simple.prepare(output, candidate, candidate_sha.upper())
    plan = {"schema": PROFILE, "output": str(output), "candidate": str(candidate),
        "candidate_sha256": candidate_sha.upper(), "inherited_v14_plan": base_plan,
        "purpose": "measure one integer step from two exact backward-seek endpoints at requested256FPS; query actual cvar and preserve the true after cursor; no outcome is presumed",
        "setup_commands": ["demo_timescale 1", "demo_pause"],
        "launch_fps_max_requested": 256,
        "actual_fps_cvar_readback_required": True,
        "experiment": {
        "trials": TRIALS,
        "before_and_after": "exact paused cursor bracket: two stable_tick(3, 8 seconds) read groups, matching the inherited v14 exact_tick helper",
        "dispatch": "exactly one literal demo_step_tick argument per trial; command-echo transaction is not retried",
        "measurement": "record the stable exact after tick and delta when available; preserve timeout/last-read evidence otherwise; never invent a pass",
        "independent_trial_boundary": "each next trial begins with its own explicit seek to the listed tick",
        "no_images_or_frames": True,
        "no_recording_or_injection": True,
        "semantic_deadline_seconds": MAX_SEMANTIC_SECONDS,
        "post_close_full_fence_seconds": POST_FENCE_SECONDS,
    },
        "static_arg0_review": {**pin(STATIC_ARG0_REVIEW, STATIC_ARG0_REVIEW_SHA),
                                "engine2_sha256": ENGINE2_SHA,
                                "static_zero_accepted": True,
                                "live_measurement_still_required": True},
        "native_arg0_review": {"required_before_execution": True, "status": "pending",
        "review_pin": None, "reason": "retained inherited current-server argument-zero safety gate; this does not presume outcomes for the fractional trial literals"}
    }
    if arg0_review is not None:
        require(arg0_review_sha is not None, "arg0 review path requires explicit SHA-256")
        plan["native_arg0_review"] = {"required_before_execution": True, "status": "qualified",
            **verify_arg0_review(arg0_review, arg0_review_sha)}
    plan["orchestration_pins"] = [
        pin(Path(__file__)), pin(SIMPLE, SIMPLE_SHA), pin(OWNED, OWNED_SHA),
        pin(CLOSURE, CLOSURE_SHA), pin(FAST_GUARD, FAST_GUARD_SHA),
        pin(WORKER_EXE), pin(CENSUS, CENSUS_SHA), pin(candidate, candidate_sha.upper()),
        pin(STATIC_ARG0_REVIEW, STATIC_ARG0_REVIEW_SHA),
    ]
    plan["execution_performed"] = False
    with plan_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(plan, stream, indent=2)
        stream.write("\n")
    return {"plan_path": str(plan_path), "plan_sha256": sha(plan_path),
            "execution_performed": False, "arg0_review_status": plan["native_arg0_review"]["status"]}


def stable_bracket(simple: Any, nc: Any, expected: int | None) -> dict[str, Any]:
    if expected is not None:
        row = simple.exact_tick(nc, expected)
        require(row.get("stable_exact") is True and row.get("demo_tick_reads") == [expected, expected],
                f"exact cursor bracket differs from requested paused tick {expected}")
        return row
    # The after cursor is the measurement, not an assumed unchanged tick.
    a = nc.stable_tick(3, 8)
    b = nc.stable_tick(3, 8)
    require(type(a) is int and type(b) is int and a == b,
            f"after cursor is not stable: readbacks={a},{b}")
    row = {"stable_exact": True, "demo_tick_reads": [a, b]}
    return row


def extract_last_tick(error: BaseException) -> int | None:
    match = re.search(r"last=(-?\d+)", str(error))
    return int(match.group(1)) if match else None


def call(argv: list[str], label: str, out: Path, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=timeout, check=False)
    record = {"label": label, "argv": argv, "return_code": result.returncode,
              "stdout": result.stdout, "stderr": result.stderr}
    path = out / f"{label}-invocation.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    require(result.returncode == 0, f"{label} failed: {result.stderr[-1000:]}")
    return result


def execute(plan_path: Path, plan_sha: str, arg0_review: Path, arg0_review_sha: str) -> dict[str, Any]:
    plan_path = Path(plan_path).resolve(strict=True)
    require(sha(plan_path) == plan_sha.upper(), "explicit plan SHA differs")
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    require(plan.get("schema") == PROFILE and plan.get("execution_performed") is False,
            "precision plan schema/state mismatch")
    require(plan.get("native_arg0_review", {}).get("status") == "qualified",
            "plan is blocked until independent current-server arg0 proof is pinned")
    proof = verify_arg0_review(arg0_review, arg0_review_sha)
    require(plan["native_arg0_review"].get("pin") == proof["pin"],
            "arg0 review differs from the exact plan-bound evidence")
    for row in plan["orchestration_pins"]:
        require(pin(Path(row["path"]), row["sha256"])["bytes"] == row["bytes"],
                f"plan input changed: {row['path']}")

    simple = load(SIMPLE, "step_precision_runtime_v14")
    output = Path(plan["output"]).resolve()
    candidate = Path(plan["candidate"]).resolve(strict=True)
    require(not output.exists() and candidate == DEFAULT_CANDIDATE.resolve(strict=True) and
            sha(candidate) == plan["candidate_sha256"], "run output or candidate no longer matches plan")
    require(simple.prepare(output, candidate, plan["candidate_sha256"]) == plan.get("inherited_v14_plan"),
            "current inherited source/profile qualification differs from the frozen plan")
    output.mkdir()
    receipt: dict[str, Any] = {"schema": PROFILE, "plan_sha256": plan_sha.upper(),
        "arg0_review": proof, "candidate": pin(candidate, plan["candidate_sha256"]),
        "native_launch_started": False, "images": 0, "recording": False,
        "acceptance": False, "trials": [], "closed": False}
    attempted = False
    handle = None
    kernel = None
    helper = None
    session = None
    nc = None
    failure: BaseException | None = None
    deadline = time.monotonic() + MAX_SEMANTIC_SECONDS
    try:
        pre = output / "before-host.json"
        call([str(simple.PW), "-NoProfile", "-File", str(CENSUS), "-Output", str(pre)], "before-host", output)
        pre_state = json.loads(pre.read_text(encoding="utf-8-sig"))
        receipt["pre_host"] = {"path": str(pre), "sha256": sha(pre), "state": pre_state}
        require(pre_state.get("occupancy_and_known_baselines_clear") is True and
                pre_state.get("apps") == [] and pre_state.get("ports") == [],
                "full preflight host census is not clear")
        wrapper = load(OWNED, "step_precision_owned_wrapper")
        helper = wrapper.load_helper()
        base = [sys.executable, str(OWNED), "--out", str(output), "--demo", str(candidate),
                "--demo-sha256", plan["candidate_sha256"], "--port", str(PORT)]
        call(base + ["preflight"], "owned-preflight", output)
        attempted = True
        receipt["native_launch_started"] = True
        call(base + ["launch", "--fps-max", "256"], "owned-launch", output, timeout=150)
        session = helper.Session(output, PORT)
        session.assert_owned()
        session_data = dict(session.data)
        require(int(session_data.get("port", -1)) == PORT and
                session_data.get("demo_sha256_pin", "").upper() == plan["candidate_sha256"].upper(),
                "owned helper session does not bind the planned demo/NetCon endpoint")
        receipt["owner"] = {key: session_data.get(key) for key in (
            "cs2_pid", "cs2_creation", "expected_process_start_utc_ticks", "owner_token",
            "hlae_pid", "hlae_creation", "hlae_start_utc_ticks", "owner_token_verified",
            "hlae_owner_verified", "port", "demo_path", "demo_sha256_pin")}
        kernel = C.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [C.c_uint32, C.c_int, C.c_uint32]
        kernel.OpenProcess.restype = C.c_void_p
        kernel.GetExitCodeProcess.argtypes = [C.c_void_p, C.POINTER(C.c_uint32)]
        kernel.CloseHandle.argtypes = [C.c_void_p]
        handle = kernel.OpenProcess(0x1000 | 0x100000, False, int(session_data["cs2_pid"]))
        require(bool(handle), "could not retain exact owned-process exit handle")
        nc = helper.NetCon(session)
        try:
            nc.connect()
            simple.record_console_commands(nc, output, session.assert_owned)
            session.assert_owned()
            setup_reply = nc.command(plan["setup_commands"], timeout=8.0)
            session.assert_owned()
            simple.write(output / "precision-setup-command.json", {
                "commands": plan["setup_commands"], "dispatch_count": 1,
                "reply": setup_reply, "demo_timescale_changed_only_before_trials": True})
            fps_reply = nc.command(["fps_max"], timeout=8.0)
            session.assert_owned()
            receipt["controlled_launch_fps"] = {"requested": 256, "raw_reply": fps_reply, "query_dispatches": 1, "fix_claim": False}
            simple.write(output / "controlled-launch-fps-readback.json", receipt["controlled_launch_fps"])
            for trial in TRIALS:
                require(time.monotonic() < deadline, "360-second semantic probe budget expired")
                session.assert_owned()
                anchor = helper.seek_paused_tick(nc, trial["anchor_tick"])
                stable_bracket(simple, nc, trial["anchor_tick"])
                simple.write(output / (trial["id"] + "-anchor.json"), anchor)
                seek = helper.seek_paused_tick(nc, trial["seek_tick"])
                before = stable_bracket(simple, nc, trial["seek_tick"])
                session.assert_owned()
                command = f"demo_step_tick {trial['argument_literal']}"
                record: dict[str, Any] = {"id": trial["id"], "seek_tick": trial["seek_tick"],
                    "anchor_receipt": anchor, "seek_receipt": seek, "before": before, "command": command,
                    "argument_literal": trial["argument_literal"],
                    "dispatch_attempts": 1, "sent_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "acknowledgement": None, "after": None, "observed_tick": None,
                    "delta": None, "measurement_error": None, "corrective_command_dispatched": False}
                try:
                    record["acknowledgement"] = nc.command([command], timeout=8.0)
                except BaseException as exc:
                    record["measurement_error"] = {"phase": "command_ack", "type": type(exc).__name__,
                                                    "message": str(exc), "last_tick": extract_last_tick(exc)}
                else:
                    try:
                        after = stable_bracket(simple, nc, None)
                        record["after"] = after
                        record["observed_tick"] = after["demo_tick_reads"][-1]
                        record["delta"] = record["observed_tick"] - trial["seek_tick"]
                    except BaseException as exc:
                        record["measurement_error"] = {"phase": "after_bracket", "type": type(exc).__name__,
                            "message": str(exc), "last_tick": extract_last_tick(exc)}
                        record["observed_tick"] = extract_last_tick(exc)
                        if record["observed_tick"] is not None:
                            record["delta"] = record["observed_tick"] - trial["seek_tick"]
                session.assert_owned()
                record["completed_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
                receipt["trials"].append(record)
                simple.write(output / f"trial-{trial['id']}.json", record)
            receipt["semantic_budget_seconds"] = MAX_SEMANTIC_SECONDS
            receipt["measurement_summary"] = {row["id"]: {"argument": row["command"].rsplit(" ", 1)[-1],
                "seek_tick": row["seek_tick"], "observed_tick": row["observed_tick"], "delta": row["delta"],
                "error": row["measurement_error"]} for row in receipt["trials"]}
        finally:
            nc.close()
    except BaseException as exc:
        failure = exc
        receipt["failure"] = {"type": type(exc).__name__, "message": str(exc)}
    finally:
        if attempted and (output / "session.json").is_file() and helper is not None:
            try:
                utility = load(CLOSURE, "step_precision_graceful_close")
                receipt["cleanup"] = utility.graceful_release(output,
                    SimpleNamespace(HELPER=OWNED, DEMO=candidate, DEMO_SHA256=plan["candidate_sha256"], HLAE=helper.HLAE),
                    helper, timeout=15)
                require(handle is not None, "owned exit handle was not retained")
                code = C.c_uint32()
                require(bool(kernel.GetExitCodeProcess(handle, C.byref(code))), "owned exit code query failed")
                receipt["owned_exit_code"] = int(code.value)
                require(code.value == 0, "owned process did not exit normally")
                receipt["closed"] = True
            except BaseException as exc:
                receipt["cleanup_failure"] = {"type": type(exc).__name__, "message": str(exc)}
        if handle:
            kernel.CloseHandle(handle)
        if receipt.get("closed") is True:
            end = time.monotonic() + POST_FENCE_SECONDS
            samples = []
            try:
                while True:
                    path = output / f"post-host-{len(samples)}.json"
                    argv = [str(simple.PW), "-NoProfile", "-File", str(CENSUS), "-Output", str(path)]
                    census = subprocess.run(argv, capture_output=True, text=True,
                                            encoding="utf-8", errors="replace", check=False)
                    simple.write(output / f"post-host-{len(samples)}-invocation.json", {
                        "label": f"post-host-{len(samples)}", "argv": argv,
                        "return_code": census.returncode, "stdout": census.stdout,
                        "stderr": census.stderr})
                    require(path.is_file(), "post-census query failed without a retained report")
                    state = json.loads(path.read_text(encoding="utf-8-sig"))
                    samples.append({"path": str(path), "sha256": sha(path), "state": state})
                    receipt["post_host_samples"] = samples
                    if census.returncode == 0 and state.get("occupancy_and_known_baselines_clear") is True and state.get("apps") == [] and state.get("ports") == []:
                        receipt["post_host_clear"] = True
                        break
                    require(state.get("apps") == [] and
                            all(row.get("matches") is True for row in state.get("baselines", [])) and
                            state.get("latest_all_nvidia_provider_event", {}).get("id") == 153 and
                            state.get("latest_all_nvidia_provider_event", {}).get("record_id") == 76139,
                            "post-close app or baseline mismatch; preserve custody")
                    ports = state.get("ports")
                    require(isinstance(ports, list) and bool(ports) and all(
                        type(row.get("OwningProcess")) is int and row["OwningProcess"] == 0 and
                        ((type(row.get("State")) is int and row["State"] == 11) or row.get("State") == "TimeWait")
                        for row in ports), "post-close endpoint is not an inert TIME_WAIT row")
                    require(time.monotonic() < end, "inert endpoint drain exceeded 180 seconds")
                    time.sleep(5)
            except BaseException as exc:
                receipt["post_host_failure"] = {"type": type(exc).__name__, "message": str(exc)}
        with (output / "probe-result.json").open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2)
            stream.write("\n")
    if failure is not None:
        raise failure
    require(receipt.get("closed") is True and receipt.get("owned_exit_code") == 0 and
            receipt.get("post_host_clear") is True, "normal owned close and complete post-close fence were not proved")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    prepare = sub.add_parser("prepare", help="create a read-only plan; never launches")
    prepare.add_argument("--plan", type=Path, required=True)
    prepare.add_argument("--out", type=Path, required=True)
    prepare.add_argument("--candidate", type=Path, default=DEFAULT_CANDIDATE)
    prepare.add_argument("--candidate-sha256", default=DEFAULT_CANDIDATE_SHA)
    prepare.add_argument("--arg0-review", type=Path)
    prepare.add_argument("--arg0-review-sha256")
    run = sub.add_parser("execute", help="launch only after a plan-bound native arg0 review")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--plan-sha256", required=True)
    run.add_argument("--arg0-review", type=Path, required=True)
    run.add_argument("--arg0-review-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "prepare":
            result = prepare_plan(args.plan, args.out, args.candidate, args.candidate_sha256,
                                  args.arg0_review, args.arg0_review_sha256)
        else:
            result = execute(args.plan, args.plan_sha256, args.arg0_review, args.arg0_review_sha256)
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "refused", "error": f"{type(exc).__name__}: {exc}",
                          "native_launch_started": False}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

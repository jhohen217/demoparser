"""Bounded no-image controller-clock failure-retention diagnostic.

Prepare-only unless an exact prepared-plan SHA is supplied. It uses the frozen
Pose17 owner/startup/backward-seek/named-target path, then makes one wrapped
World2 read. It never injects, snapshots, advances, retries, or changes the
candidate. Any reader exception remains in the failure-reader sidecar.
"""
from __future__ import annotations
import argparse, ctypes as C, hashlib, importlib.util, json, os, subprocess, sys, time, traceback
from ctypes import wintypes as W
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / ".scratch"
POSE = HERE / "run_corrected_combined_exact_pose_14188_v17.py"
POSE_SHA = "88E4D5AAE683829DA6D8010DBC6759DFD6700F3210C6D0C5A060F18F0CF930AA"
FAILURE_READER = HERE / "read_world_failure_evidence_14188_v1.py"
FAILURE_READER_SHA = "3C602934AF17DF80140506A9E0AEA262D0DB1F08EF5376BE658F1C35C859F4C9"
WORLD2_READER = HERE / "read_owned_world_14188_v2.py"
WORLD2_SHA = "6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84"
SOURCE_POSE_PLAN = ROOT / "reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/pose17-root-plan.json"
SOURCE_POSE_PLAN_SHA = "02048F2F864A43017638BB5A0A307BC2D68EE1B3FF63985526DEE6E70DBF0D6B"
OUTPUT_DEFAULT = SCRATCH / "final-14188-controller-clock-failure-v1-root"
PLAN_DEFAULT = HERE / "controller-clock-failure-diagnostic-root-plan.json"
RAW_CLOCK = ROOT/'tools/weapon_zoo/read_owned_pause_client_clock_14188_v1.py'
RAW_CLOCK_SHA = '7301A5E23B897C111A6493E090671013C3A637A2578C968DF8EA1D50E1E5D736'
PARENT = HERE/'run_world2_failure_diagnostic_14188_v1.py'
PARENT_SHA = '499706A1A06D4E8A0DFB483102DD2759947FE8187EBBB1C9ACC4BBD2E79E717A'
FROZEN_RAW_CALLER = HERE/'run_world2_raw_clock_diagnostic_14188_v1.py'
FROZEN_RAW_CALLER_SHA = '9B0B05131DF9EE1CF557428AD975A56E6272DD362FA09BF3C53B202A980A1D9A'
CONTROLLER_FAILURE = ROOT/'tools/weapon_zoo/read_controller_clock_failure_14188_v1.py'
CONTROLLER_FAILURE_SHA = '7EAF139A6CF71D958529667AB46E9031DF88836D4618382AC195D6D054116D9C'
CONTROLLER_FAILURE_TEST = ROOT/'tools/weapon_zoo/test_read_controller_clock_failure_14188_v1.py'
CONTROLLER_FAILURE_TEST_SHA = '5C0D2142D20CDB62EC243224CF7EF0A22DBA3E75598D62062F0D75FFFB328B26'
CONTROLLER_FAILURE_REVIEW = ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/controller-clock-failure-wrapper-cpu-review-v1.json'
CONTROLLER_FAILURE_REVIEW_SHA = 'BF55E6F73A6DBF5FBB2A3E3AF70B189C4ECF979156B892247E0D68AC6D80E4C1'
PROCESS_ROOT = "B:\\kajiya-main\\target\\conversation-runs\\"
PROCESS_QUERY = r"""
$ErrorActionPreference = 'Stop'
try {
  $prefix = 'B:\kajiya-main\target\conversation-runs\'
  $rows = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop | Where-Object {
    $_.ExecutablePath -and $_.ExecutablePath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)
  } | ForEach-Object { [pscustomobject]@{ process_id=[int]$_.ProcessId; name=[string]$_.Name; executable_path=[string]$_.ExecutablePath; creation_date=[string]$_.CreationDate } })
  [pscustomobject]@{ ok=$true; processes=$rows } | ConvertTo-Json -Depth 4 -Compress
} catch {
  [pscustomobject]@{ ok=$false; error=[string]$_.Exception.Message; processes=@() } | ConvertTo-Json -Depth 4 -Compress
  exit 1
}
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest().upper()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pose = load(POSE, "world2_failure_pose17_api")
simple = pose.simple
failure_evidence = load(FAILURE_READER, "world2_failure_evidence_api")


def canonical_output(out):
    out = Path(out)
    require(out.is_absolute() and out.drive.lower() == "c:" and out.parent == SCRATCH and out.resolve() == out,
            "Diagnostic output must be a direct C scratch child")
    require(out == OUTPUT_DEFAULT, "Only the reviewed create-new diagnostic root is admitted")
    for path in (out, *out.parents):
        if path.exists():
            require(not path.is_symlink() and not path.stat().st_file_attributes & 0x400,
                    "Reparse output path refused")
    require(not out.exists(), "Create-new diagnostic output required")
    return out


def prepare(out, source_plan_path, source_plan_sha):
    require(sha(POSE) == POSE_SHA, "Frozen Pose17 runtime changed")
    require(sha(FAILURE_READER) == FAILURE_READER_SHA, "Frozen World failure evidence wrapper changed")
    require(sha(WORLD2_READER) == WORLD2_SHA, "Frozen World2 reader changed")
    require(sha(PARENT) == PARENT_SHA and sha(RAW_CLOCK) == RAW_CLOCK_SHA, 'Frozen raw clock diagnostic inputs differ')
    raw_clock = load(RAW_CLOCK, 'raw_clock_diagnostic_cpu_api')
    raw_pins = raw_clock.verify()
    controller_pins = {str(p): h for p,h in [(FROZEN_RAW_CALLER,FROZEN_RAW_CALLER_SHA),
        (CONTROLLER_FAILURE,CONTROLLER_FAILURE_SHA),(CONTROLLER_FAILURE_TEST,CONTROLLER_FAILURE_TEST_SHA),
        (CONTROLLER_FAILURE_REVIEW,CONTROLLER_FAILURE_REVIEW_SHA)]}
    require(all(sha(p)==h for p,h in controller_pins.items()), 'Frozen controller failure evidence inputs differ')
    controller_wrapper = load(CONTROLLER_FAILURE, 'controller_clock_failure_cpu_api')
    controller_pins.update(controller_wrapper.verify())
    out = canonical_output(out)
    source_plan_path = Path(source_plan_path)
    require(source_plan_path == SOURCE_POSE_PLAN and source_plan_path.is_absolute() and source_plan_path.is_file() and
            source_plan_sha.upper() == SOURCE_POSE_PLAN_SHA and sha(source_plan_path) == SOURCE_POSE_PLAN_SHA,
            "Explicit Pose17 source-plan path/hash differs")
    source_plan = json.loads(source_plan_path.read_text(encoding="utf-8-sig"))
    require(source_plan.get("schema") == "corrected-combined-context-pose-plan.14188.v17",
            "Only the exact prepared Pose17 source contract is accepted")
    require(source_plan.get("acceptance") is False and source_plan.get("images_requested") is False,
            "Parent source plan is outside the no-image diagnostic scope")
    # Re-run the frozen Pose17 admission using its actual inputs, substituting
    # only this create-new output directory. This verifies candidate, bindings,
    # recipe inputs, the direct query adapter, and all transitive pins.
    parent_plan = pose.prepare(out, Path(source_plan["candidate"]), source_plan["candidate_sha256"],
                               Path(source_plan["binding_receipt"]), source_plan["binding_receipt_sha256"],
                               Path(source_plan["recipe_inputs"]))
    regenerated_source = dict(parent_plan)
    regenerated_source["output"] = source_plan["output"]
    require(regenerated_source == source_plan, "Frozen Pose17 source contract differs from current prepare inputs")
    require(parent_plan.get("schema") == "corrected-combined-context-pose-plan.14188.v17" and
            parent_plan.get("acceptance") is False and parent_plan.get("images_requested") is False,
            "Pose17 API did not admit the no-image parent contract")
    require(parent_plan["backward_anchor_tick"] == 7750 and parent_plan["public_ticks"] == [1547, 1549, 1551],
            "Pose17 target clock contract changed")
    selector = pose.named_selector
    require(selector.NAMES.is_file() and sha(selector.NAMES) == selector.NAMES_SHA,
            "Exact reciprocal-name reader changed")
    pins = dict(parent_plan["pins"])
    pins.update(raw_pins)
    pins.update(controller_pins)
    pins[str(PARENT)] = PARENT_SHA
    pins[str(Path(__file__))] = sha(__file__)
    pins[str(POSE)] = POSE_SHA
    pins[str(FAILURE_READER)] = FAILURE_READER_SHA
    pins[str(WORLD2_READER)] = WORLD2_SHA
    pins[str(source_plan_path)] = source_plan_sha.upper()
    pins[str(selector.NAMES)] = selector.NAMES_SHA
    pins[str(simple.CENSUS)] = sha(simple.CENSUS)
    pins[str(simple.PW)] = sha(simple.PW)
    return {
        "schema": "owned-controller-clock-failure-diagnostic-plan.14188.v1",
        "output": str(out), "source_pose_plan": str(source_plan_path),
        "source_pose_plan_sha256": source_plan_sha.upper(),
        "candidate": parent_plan["candidate"], "candidate_sha256": parent_plan["candidate_sha256"],
        "binding_receipt": parent_plan["binding_receipt"],
        "binding_receipt_sha256": parent_plan["binding_receipt_sha256"],
        "recipe_inputs": parent_plan["recipe_inputs"], "recipe_inputs_sha256": parent_plan["recipe_inputs_sha256"],
        "pins": pins, "pose17_plan_contract": parent_plan,
        "target": {"public_tick": 1547, "pawn_index": 298, "spec_mode": 3,
                   "name_reader": str(selector.NAMES), "name_reader_sha256": selector.NAMES_SHA},
        "controller_failure_reader": str(CONTROLLER_FAILURE), "controller_failure_reader_sha256": CONTROLLER_FAILURE_SHA,
        "controller_failure_only_retention": True, "controller_original_argv_unchanged": True,
        "raw_clock_reader": str(RAW_CLOCK), "raw_clock_reader_sha256": RAW_CLOCK_SHA,
        "raw_clock_brackets": 3, "raw_clock_interval_ms": 100, "raw_clock_before_selector": True,
        "world2_failure_reader": str(FAILURE_READER),
        "world2_failure_reader_sha256": FAILURE_READER_SHA,
        "process_fence": {"query": "Win32_Process.ExecutablePath prefix only", "path_prefix": PROCESS_ROOT,
                          "checked_before_launch": True, "checked_at_final_host_fence": True},
        "stage_order": ["prelaunch_full_host_census", "conversation_process_path_census",
                        "owned_launch_and_startup_pause", "backward_anchor_7750", "paused_seek_1547",
                        "raw_unadmitted_engine_client_clock_read", "reciprocal_name_and_spec_player_mode3", "single_pre_injection_world2_read",
                        "normal_owned_finish_and_restore", "repeated_full_host_and_process_path_fence"],
        "routine_timeout_seconds": 240, "inert_timewait_drain_seconds": 180,
        "primary_world2_read_attempts": 1, "selector_observer_world2_reads": 2,
        "ordinary_steps": 0, "injection_attempts": 0,
        "snapshots": 0, "images": 0, "candidate_modified": False,
        "acceptance": False, "scope": "One pre-injection World2 read after target298 spec_mode3 at public tick1547; failure evidence only.",
    }


def write_new(path, data):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def run_process_query(out, label):
    path = out / (label + ".json")
    invocation = out / (label + "-invocation.json")
    r = subprocess.run([str(simple.PW), "-NoProfile", "-NonInteractive", "-Command", PROCESS_QUERY],
                       capture_output=True, text=True)
    write_new(invocation, {"argv": [str(simple.PW), "-NoProfile", "-NonInteractive", "-Command", PROCESS_QUERY],
                           "returncode": r.returncode, "stdout": r.stdout, "stderr": r.stderr})
    require(r.returncode == 0, "Conversation-runs CIM path check failed")
    data = json.loads(r.stdout)
    require(data.get("ok") is True and type(data.get("processes")) is list,
            "Conversation-runs CIM path query returned an invalid envelope")
    write_new(path, data)
    return {"path": str(path), "sha256": sha(path), "report": data}


def require_no_conversation_processes(report):
    require(report.get("ok") is True and type(report.get("processes")) is list,
            "Conversation-runs CIM path query returned an invalid envelope")
    require(not report["processes"], "A conversation-runs executable is already active")


def run_census(out, label, allow_inert_timewait=False):
    path = out / (label + ".json")
    invocation = out / (label + "-invocation.json")
    argv = [str(simple.PW), "-NoProfile", "-File", str(simple.CENSUS), "-Output", str(path)]
    r = subprocess.run(argv, capture_output=True, text=True)
    write_new(invocation, {"argv": argv, "returncode": r.returncode, "stdout": r.stdout, "stderr": r.stderr})
    require(path.is_file(), "Full host census did not write its report")
    state = json.loads(path.read_text(encoding="utf-8-sig"))
    require(r.returncode == 0 or (allow_inert_timewait and r.returncode == 1), "Full host census command failed")
    return {"path": str(path), "sha256": sha(path), "returncode": r.returncode, "report": state}


def host_clear(state):
    expected_baselines = {
        r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\gameinfo.gi": "8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621",
        r"C:\temp\ag2-native-finalization-20260930\lookat.txt": "8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7",
        r"C:\demoparser\lookat.txt": "7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7",
    }
    baselines = state.get("baselines", [])
    baseline_ok = (len(baselines) == 3 and
                   {x.get("path"): x.get("expected_sha256") for x in baselines} == expected_baselines and
                   all(x.get("matches") is True and x.get("observed_sha256") == x.get("expected_sha256")
                       for x in baselines))
    ports = state.get("ports", [])
    ports_ok = len(ports) == 0
    return (state.get("schema") == "conversion-lane-read-only-census.14188.v2" and
            state.get("build_manifest_sha256") == "91917793E96FEC8C0B138AF7FE69EB2EEF440E8820E467E80A3430EF6A0F64F6" and
            state.get("occupancy_and_known_baselines_clear") is True and not state.get("apps") and
            baseline_ok and ports == [] and ports_ok and
            state.get("latest_all_nvidia_provider_event", {}).get("id") == 153 and
            state.get("latest_all_nvidia_provider_event", {}).get("record_id") == 76139)


def inert_timewait_only(state):
    ports = state.get("ports", [])
    return bool(ports) and all(type(x.get("OwningProcess")) is int and x["OwningProcess"] == 0 and
                               ((type(x.get("State")) is int and x["State"] == 11) or x.get("State") == "TimeWait")
                               for x in ports)


class World2ReadFailure(subprocess.CalledProcessError):
    def __init__(self, label, returncode, invocation, sidecar):
        super().__init__(returncode, invocation["argv"], output=invocation["stdout"], stderr=invocation["stderr"])
        self.label = label
        self.returncode = returncode
        self.invocation = invocation
        self.sidecar = sidecar


def execute(plan_path, plan_sha):
    require(sha(plan_path) == plan_sha.upper(), "Explicit diagnostic plan SHA differs")
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8-sig"))
    require(prepare(Path(plan["output"]), Path(plan["source_pose_plan"]), plan["source_pose_plan_sha256"]) == plan,
            "Prepared diagnostic plan/input changed")
    out = Path(plan["output"])
    out.mkdir()
    helper = pose.pose.load_helper(Path(plan["candidate"]), plan["candidate_sha256"])
    base = [sys.executable, str(pose.OWNED), "--out", str(out), "--demo", plan["candidate"],
            "--demo-sha256", plan["candidate_sha256"], "--port", str(pose.PORT)]
    receipt = {"schema": "owned-controller-clock-failure-diagnostic-run.14188.v1", "plan_sha256": plan_sha.upper(),
               "output": str(out),
               "pins": plan["pins"], "candidate": plan["candidate"], "candidate_sha256": plan["candidate_sha256"],
               "acceptance": False, "images": 0, "ordinary_steps": 0, "injection_attempts": 0,
               "closed": False, "world2_reader_invocations": 0, "selector_observer_world2_reads": 0,
               "primary_world2_read_attempts": 0}
    deadline = time.monotonic() + 240
    attempted = False
    handle = None
    kernel = None
    nc = None
    sess = None
    failure = None
    world2_failure = None
    world2_terminal_error = None

    def remaining():
        require(time.monotonic() <= deadline, "World2 diagnostic routine deadline exceeded")

    def call(argv, label, success=True):
        remaining()
        if sess is not None:
            sess.assert_owned()
        r = subprocess.run(argv, capture_output=True, text=True)
        write_new(out / (label + "-invocation.json"), {"argv": argv, "returncode": r.returncode,
                                                       "stdout": r.stdout, "stderr": r.stderr})
        if success:
            require(r.returncode == 0, label + " failed")
        return r

    def names():
        p = out / "reciprocal-controller-names-1547-298.json"
        argv = [sys.executable, str(CONTROLLER_FAILURE), "--pid", str(sess.data["cs2_pid"]),
                "--expected-process-start-utc-ticks", str(sess.data["expected_process_start_utc_ticks"]),
                "--owner-token", sess.data["owner_token"], "--indices", "298", "--output", str(p)]
        call(argv, "reciprocal-controller-names")
        return json.loads(p.read_text(encoding="utf-8-sig"))

    def read_world2(label, observer_only=False):
        nonlocal world2_failure
        remaining()
        stem = label.replace("/", "-")
        output = out / (stem + ".json")
        sidecar = output.with_name(output.name + ".failure.json")
        argv = [sys.executable, str(FAILURE_READER), "--reader", "world2", "--pid", str(sess.data["cs2_pid"]),
                "--expected-process-start-utc-ticks", str(sess.data["expected_process_start_utc_ticks"]),
                "--owner-token", sess.data["owner_token"], "--target-index", "298", "--output", str(output)]
        if observer_only:
            argv.append("--observer-only")
        receipt["world2_reader_invocations"] += 1
        if observer_only:
            receipt["selector_observer_world2_reads"] += 1
        else:
            receipt["primary_world2_read_attempts"] += 1
        r = call(argv, label, success=False)
        row = {"stage": label, "argv": argv, "returncode": r.returncode, "stdout": r.stdout, "stderr": r.stderr,
               "output": str(output), "sidecar": str(sidecar), "failure_evidence_retained": sidecar.is_file()}
        if sidecar.is_file():
            row["sidecar_sha256"] = sha(sidecar)
            row["failure_evidence"] = json.loads(sidecar.read_text(encoding="utf-8-sig"))
        if r.returncode != 0:
            require(sidecar.is_file(), "World2 failed without its failure-evidence sidecar")
            world2_failure = row
            raise World2ReadFailure(label, r.returncode, row, sidecar)
        require(output.is_file() and not sidecar.exists(), "World2 success/output and failure sidecar conflict")
        data = json.loads(output.read_text(encoding="utf-8-sig"))
        row["output_sha256"] = sha(output)
        receipt.setdefault("world2_reads", []).append(row)
        return data

    try:
        before_processes = run_process_query(out, "before-conversation-runs-processes")
        receipt["before_conversation_processes"] = before_processes
        require_no_conversation_processes(before_processes["report"])
        before = run_census(out, "before-host")
        receipt["before_host_census"] = before
        require(host_clear(before["report"]), "Prelaunch full host census is not clear")
        call(base + ["preflight"], "owned-preflight")
        attempted = True
        call(base + ["launch", "--fps-max", "256"], "owned-launch")
        sess = helper.Session(out, pose.PORT)
        sess.assert_owned()
        receipt["owner"] = dict(sess.data)
        kernel = C.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        kernel.OpenProcess.restype = W.HANDLE
        kernel.GetExitCodeProcess.argtypes = [W.HANDLE, C.POINTER(W.DWORD)]
        kernel.CloseHandle.argtypes = [W.HANDLE]
        handle = kernel.OpenProcess(0x1000 | 0x100000, False, sess.data["cs2_pid"])
        require(bool(handle), "Owned process exit handle unavailable")
        nc = helper.NetCon(sess)
        nc.connect()
        pose.passive_query.record_console_commands(helper, nc, out, sess.assert_owned)
        worker_installed = out / "passive-query-worker-installed.json"
        require(worker_installed.is_file(), "Direct passive-query worker installation receipt absent")
        receipt["passive_query_backend"] = {"path": str(worker_installed), "sha256": sha(worker_installed),
                                            "report": json.loads(worker_installed.read_text(encoding="utf-8-sig"))}
        receipt["startup_pause"] = pose.cadence.startup(nc, helper, Path(plan["candidate"]), sess, out, pose.load)
        receipt["backward_anchor"] = helper.seek_paused_tick(nc, 7750)
        simple.exact_tick(nc, 7750)
        receipt["target_seek"] = helper.seek_paused_tick(nc, 1547)
        simple.exact_tick(nc, 1547)
        raw_path = out / "pause-client-clock-before-selector.json"
        call([sys.executable, '-B', str(RAW_CLOCK), '--pid', str(sess.data['cs2_pid']),
              '--expected-process-start-utc-ticks', str(sess.data['expected_process_start_utc_ticks']),
              '--owner-token', sess.data['owner_token'], '--interval-ms', '100',
              '--output', str(raw_path)], 'pause-client-clock-before-selector')
        receipt['raw_clock_diagnostic'] = {'path': str(raw_path), 'sha256': sha(raw_path),
            'external_public_tick_annotation': 1547, 'annotation_is_not_raw_clock_relation': True,
            'measurement_unadmitted': True, 'acceptance': False}
        simple.exact_tick(nc, 1547)
        receipt["selector"] = pose.named_selector.select(
            nc, 1547, 298, sess, out, names,
            lambda label: read_world2("selector-" + label, observer_only=True),
            simple.exact_tick, pose.write,
        )
        try:
            body = read_world2("pre-injection-world2", observer_only=False)
            pose.admit_observer(body)
            receipt["world2_read"] = {"status": "succeeded", "output": str(out / "pre-injection-world2.json"),
                                       "sha256": sha(out / "pre-injection-world2.json")}
            receipt["diagnostic_outcome"] = "world2_failure_not_reproduced"
        except World2ReadFailure as ex:
            world2_terminal_error = ex
            receipt["world2_failure"] = world2_failure
            receipt["world2_read"] = {"status": "failed_with_original_evidence", "stage": ex.label,
                                       "returncode": ex.returncode, "sidecar": str(ex.sidecar),
                                       "sidecar_sha256": sha(ex.sidecar)}
            receipt["diagnostic_outcome"] = ("pre_injection_world2_failure_reproduced" if ex.label == "pre-injection-world2"
                                             else "world2_failure_before_target_read")
    except World2ReadFailure as ex:
        world2_terminal_error = ex
        receipt["world2_failure"] = world2_failure
        receipt["diagnostic_outcome"] = ("pre_injection_world2_failure_reproduced" if ex.label == "pre-injection-world2"
                                         else "world2_failure_before_target_read")
        receipt["world2_read"] = {"status": "failed_with_original_evidence", "stage": ex.label,
                                   "returncode": ex.returncode, "sidecar": str(ex.sidecar),
                                   "sidecar_sha256": sha(ex.sidecar)}
    except BaseException as ex:
        failure = ex
        receipt["failure"] = {"type": type(ex).__name__, "message": str(ex), "traceback": traceback.format_exc()}
    finally:
        if nc is not None:
            try:
                nc.close()
            except BaseException as ex:
                receipt["socket_close_failure"] = {"type": type(ex).__name__, "message": str(ex)}
            worker_exit = out / "passive-query-worker-exit.json"
            if worker_exit.is_file():
                try:
                    worker = json.loads(worker_exit.read_text(encoding="utf-8-sig"))
                    receipt["passive_query_worker_exit"] = {"path": str(worker_exit), "sha256": sha(worker_exit), "report": worker}
                    require(worker.get("adapter") == "direct-passive-owned-query-console.14188.v1" and
                            worker.get("backend_identity_verified") is True and
                            worker.get("inherited_queries_restored") is True and
                            worker.get("session_guard_method_unchanged") is True and
                            worker.get("normal_stdin_eof") is True and worker.get("exit_code") == 0 and
                            not any(k.endswith("_error") and v is not None for k, v in worker.items()),
                            "Passive query worker/socket restoration did not close cleanly")
                except BaseException as ex:
                    receipt["passive_query_worker_close_failure"] = {"type": type(ex).__name__, "message": str(ex)}
            else:
                receipt["passive_query_worker_close_failure"] = {"type": "MissingReceipt", "message": "Passive query worker exit receipt absent"}
        if attempted and (out / "session.json").is_file():
            try:
                r = subprocess.run(base + ["finish"], capture_output=True, text=True)
                write_new(out / "owned-finish-invocation.json", {"argv": base + ["finish"], "returncode": r.returncode,
                                                                  "stdout": r.stdout, "stderr": r.stderr})
                receipt["finish_returncode"] = r.returncode
                code = W.DWORD()
                require(handle is not None and kernel.GetExitCodeProcess(handle, C.byref(code)),
                        "Owned exit status unavailable after finish")
                receipt["owned_exit_code"] = code.value
                require(r.returncode == 0 and code.value == 0, "Owned normal finish/exit failed; original evidence retained")
                final_session = helper.Session(out, pose.PORT)
                require(final_session.data.get("lookat_restored") is True and final_session.data.get("cs2_pid") is None and
                        not helper.base.game_processes(), "Owned process absence/config restore not established")
                receipt["closed"] = True
            except BaseException as ex:
                receipt["cleanup_failure"] = {"type": type(ex).__name__, "message": str(ex)}
        if handle and kernel is not None:
            kernel.CloseHandle(handle)
        if receipt.get("closed"):
            end = time.monotonic() + 180
            samples = []
            try:
                while True:
                    remaining_processes = run_process_query(out, "post-conversation-runs-processes-" + str(len(samples)))
                    census = run_census(out, "post-host-" + str(len(samples)), allow_inert_timewait=True)
                    sample = {"census": census, "conversation_processes": remaining_processes}
                    samples.append(sample)
                    receipt["post_host_samples"] = samples
                    no_other_processes = not remaining_processes["report"]["processes"]
                    require_no_conversation_processes(remaining_processes["report"])
                    if census["returncode"] == 0 and host_clear(census["report"]) and no_other_processes:
                        receipt["post_host_clear"] = True
                        break
                    state = census["report"]
                    require(not state.get("apps") and all(x.get("matches") is True for x in state.get("baselines", [])) and
                            state.get("latest_all_nvidia_provider_event", {}).get("id") == 153 and
                            state.get("latest_all_nvidia_provider_event", {}).get("record_id") == 76139,
                            "Final host baseline/app/NVIDIA state differs")
                    require(census["returncode"] == 1 and inert_timewait_only(state) and time.monotonic() < end,
                            "Final host fence did not clear within the inert TIME_WAIT drain")
                    time.sleep(5)
            except BaseException as ex:
                receipt["post_host_failure"] = {"type": type(ex).__name__, "message": str(ex)}
        try:
            write_new(out / "controller-clock-failure-diagnostic-receipt.json", receipt)
        except BaseException as ex:
            receipt["receipt_write_failure"] = {"type": type(ex).__name__, "message": str(ex)}
            raise
    if failure:
        raise failure
    if world2_terminal_error is not None:
        raise world2_terminal_error
    require(receipt.get("closed") is True and receipt.get("post_host_clear") is True and
            receipt.get("cleanup_failure") is None and receipt.get("post_host_failure") is None and
            receipt.get("socket_close_failure") is None and receipt.get("passive_query_worker_close_failure") is None,
            "World2 diagnostic did not close normally with a clear full host fence")
    require(receipt.get("diagnostic_outcome") == "pre_injection_world2_failure_reproduced",
            "World2 failure was not reproduced at the requested pre-injection read; receipt retained")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--source-pose-plan", type=Path)
    parser.add_argument("--source-pose-plan-sha256")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    require(args.plan == PLAN_DEFAULT, "Only the reviewed root diagnostic plan path is admitted")
    if args.execute:
        require(args.plan_sha256 and args.out is None and args.source_pose_plan is None,
                "Execution requires only --plan and explicit --plan-sha256")
        result = execute(args.plan, args.plan_sha256)
        print(json.dumps({"receipt": str(Path(result["output"]) / "controller-clock-failure-diagnostic-receipt.json"),
                          "diagnostic_outcome": result["diagnostic_outcome"], "acceptance": False}, indent=2))
    else:
        require(args.out is not None and args.source_pose_plan is not None and args.source_pose_plan_sha256,
                "Prepare requires --out and explicit frozen Pose17 source-plan path/hash")
        plan = prepare(args.out, args.source_pose_plan, args.source_pose_plan_sha256)
        write_new(args.plan, plan)
        print(json.dumps({"plan": str(args.plan), "sha256": sha(args.plan), "native_execution": False}, indent=2))


if __name__ == "__main__":
    main()
